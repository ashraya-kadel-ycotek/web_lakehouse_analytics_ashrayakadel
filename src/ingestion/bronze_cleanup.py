"""Clean up the Bronze table: merge small files and remove old versions."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import pyarrow as pa
from pyarrow.fs import FileSelector
from pyiceberg.expressions import And, EqualTo, GreaterThanOrEqual, LessThanOrEqual
from pyiceberg.table import Table

logger = logging.getLogger(__name__)

# A failed or unfinished write can leave files behind. Files younger than this are
# never deleted, because a load may still be using them.
MIN_AGE = timedelta(days=1)


def rows_per_date(table: Table) -> dict[date, int]:
    """Count the sessions of each date."""
    dates = table.scan(selected_fields=("_source_date",)).to_arrow()
    counts = dates.group_by("_source_date").aggregate([([], "count_all")])
    return {
        row["_source_date"]: row["count_all"]
        for row in sorted(counts.to_pylist(), key=lambda row: row["_source_date"])
    }


def merge_small_files(table: Table) -> None:
    """Merge the daily files into about three files per month.

    Ten days at a time, so that one merge fits in the memory of a laptop. The data
    does not change. A part that is already one file is skipped.
    """
    before = rows_per_date(table)

    parts = defaultdict(list)
    for day in before:
        parts[day.year, day.month, min((day.day - 1) // 10, 2)].append(day)

    for days in parts.values():
        whole_part = And(
            GreaterThanOrEqual("_source_date", days[0]),
            LessThanOrEqual("_source_date", days[-1]),
        )
        files = len(list(table.scan(row_filter=whole_part).plan_files()))
        if files == 1:
            continue
        merged = pa.concat_tables(
            table.scan(row_filter=EqualTo("_source_date", day)).to_arrow()
            for day in days
        )
        table.overwrite(merged, overwrite_filter=whole_part)
        logger.info("%s to %s: merged %s files into 1.", days[0], days[-1], files)

    if rows_per_date(table) != before:
        raise RuntimeError("Merging changed the number of rows in Bronze.")


def expire_versions(table: Table, older_than: datetime) -> None:
    """Remove versions older than the given time. The current one always stays."""
    before = len(table.metadata.snapshots)
    table.maintenance.expire_snapshots().older_than(older_than).commit()
    table.refresh()
    logger.info("Versions: %s before, %s now.", before, len(table.metadata.snapshots))


def _path(uri: str) -> str:
    return uri.split("://", 1)[-1]


def _files_in_use(table: Table) -> set[str]:
    """Return every file that any remaining version needs."""
    used = {table.metadata_location}
    used.update(entry.metadata_file for entry in table.metadata.metadata_log)
    used.update(version.manifest_list for version in table.metadata.snapshots)
    used.update(table.inspect.all_manifests()["path"].to_pylist())
    used.update(table.inspect.all_files()["file_path"].to_pylist())
    return {_path(uri) for uri in used}


def delete_unused_files(table: Table, min_age: timedelta = MIN_AGE) -> int:
    """Delete stored files that no remaining version needs; return their number.

    PyIceberg removes versions from the history, but leaves their files behind.
    """
    # List first, so a file written after this moment can never be deleted.
    location = table.location()
    filesystem = table.io.fs_by_scheme(
        location.split("://", 1)[0], _path(location).split("/", 1)[0]
    )
    stored = filesystem.get_file_info(FileSelector(_path(location), recursive=True))
    newest = datetime.now(timezone.utc) - min_age

    table.refresh()
    used = _files_in_use(table)
    stored_paths = {info.path for info in stored if info.is_file}
    if not used & stored_paths:
        raise RuntimeError("No used file was found in storage, so nothing is deleted.")

    unused = [
        info
        for info in stored
        if info.is_file and info.path not in used and info.mtime < newest
    ]
    for info in unused:
        filesystem.delete_file(info.path)
    logger.info(
        "Deleted %s unused files (%.1f MB); %s files remain.",
        len(unused),
        sum(info.size for info in unused) / 1e6,
        len(stored_paths) - len(unused),
    )
    return len(unused)
