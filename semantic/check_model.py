# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6.0.3"]
# ///
"""Check the Ossie model. Needs no database, so it can run on every pull request.

Run from the repository root:
    uv run semantic/check_model.py
"""

import io
import logging
import re
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from semantic_layer.model import check_model_file  # noqa: E402

# The same version as in the Airflow image.
OSSIE_COMMIT = re.search(
    r"OSSIE_COMMIT=(\w+)", (ROOT / "airflow" / "Dockerfile").read_text()
)[1]
OSSIE_DIR = Path.home() / ".cache" / "ossie" / OSSIE_COMMIT


def official_validator() -> Path:
    """Download the pinned Ossie project once."""
    if not OSSIE_DIR.exists():
        url = f"https://codeload.github.com/apache/ossie/tar.gz/{OSSIE_COMMIT}"
        with urllib.request.urlopen(url, timeout=60) as response:
            archive = tarfile.open(fileobj=io.BytesIO(response.read()))
        OSSIE_DIR.parent.mkdir(parents=True, exist_ok=True)
        archive.extractall(OSSIE_DIR.parent, filter="data")
        (OSSIE_DIR.parent / f"ossie-{OSSIE_COMMIT}").rename(OSSIE_DIR)
    return OSSIE_DIR / "validation" / "validate.py"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    try:
        check_model_file(
            ("uv", "run", "--quiet", "--script", str(official_validator()))
        )
    except ValueError as error:
        raise SystemExit(str(error)) from None

    power_bi = subprocess.run(
        ["uv", "run", "--quiet", "semantic/build_powerbi.py", "--check"],
        capture_output=True,
        text=True,
    )
    if power_bi.returncode != 0:
        raise SystemExit(power_bi.stderr.strip().splitlines()[-1])
    print(power_bi.stdout.strip())


if __name__ == "__main__":
    main()
