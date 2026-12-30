# /// script
# requires-python = ">=3.10,<3.14"
# dependencies = [
#     "apache-ossie-microsoft @ git+https://github.com/apache/ossie-converters@cf448abd741bb0ca534a9d19b0821c6ce4f7faac#subdirectory=microsoft",
# ]
# ///
"""Generate the Power BI project from the Ossie model.

Never edit the generated semantic model by hand: change the Ossie file and run
this again. The report folder is made in Power BI and is never changed here.

Run from the repository root:
    uv run semantic/build_powerbi.py

With --check it writes nothing, and fails if the project is out of date.
"""

import json
import sys
from pathlib import Path

from ossie_microsoft import convert_ossie_to_semantic_model

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from semantic_layer.model import MODEL_FILE  # noqa: E402

PROJECT_DIR = ROOT / "powerbi"

# Power BI runs on Windows and reaches PostgreSQL through the published port.
SERVER = "localhost:5432"
DATABASE = "analytics_serving"

# A level that every current Power BI Desktop can open.
COMPATIBILITY_LEVEL = 1600

# Up, down and no change.
CHANGE_FORMAT = "▲ 0.0%;▼ 0.0%;0.0%"

# Any metric, one month earlier. The other columns of the comparison build on it.
PREVIOUS = "CALCULATE(SELECTEDMEASURE(), DATEADD(dim_date[date_key], -1, MONTH))"
BOTH_MONTHS = (
    f"VAR this_month = SELECTEDMEASURE() VAR last_month = {PREVIOUS} "
    "RETURN IF(NOT ISBLANK(this_month) && NOT ISBLANK(last_month), "
)
SIGNED_FORMAT = (
    'VAR f = SELECTEDMEASUREFORMATSTRING() RETURN "+" & f & ";-" & f & ";" & f'
)


def number_format(measure: str) -> str:
    """Choose how Power BI shows a metric. Ossie has no number formats."""
    if measure.endswith("_change"):
        return CHANGE_FORMAT
    if measure.endswith(("_rate", "_abandonment")):
        return "0.00%"
    if measure.endswith(("_revenue", "_value")):
        return "$#,0.00"
    return "#,0"


def postgres_partition(partition: dict) -> dict:
    """Replace the converter's cloud placeholder with an import from PostgreSQL."""
    source = partition["source"]
    return {
        "name": partition["name"],
        "mode": "import",
        "source": {
            "type": "m",
            "expression": [
                "let",
                f'    Source = PostgreSQL.Database("{SERVER}", "{DATABASE}"),',
                f'    Data = Source{{[Schema="{source["schemaName"]}",'
                f'Item="{source["entityName"]}"]}}[Data]',
                "in",
                "    Data",
            ],
        },
    }


def place_measures(model: dict) -> None:
    """Move each metric to the first table in its formula.

    The converter puts them all on the first table of the model.
    """
    tables = {table["name"]: table for table in model["tables"]}
    measures = [m for table in tables.values() for m in table.pop("measures", [])]
    for measure in measures:
        formula = "".join(measure["expression"])
        first = min(
            (formula.find(f"{name}["), name)
            for name in tables
            if f"{name}[" in formula
        )[1]
        tables[first].setdefault("measures", []).append(measure)


def check_measures(model: dict) -> None:
    """Fail on problems that Power BI would show only as an empty or broken value."""
    for table in model["tables"]:
        columns = {column["name"].lower() for column in table["columns"]}
        for measure in table.get("measures", []):
            if "".join(measure["expression"]).strip() == "BLANK()":
                raise SystemExit(f"Metric {measure['name']} needs a DAX form.")
            if measure["name"].lower() in columns:
                raise SystemExit(f"Metric {measure['name']} has the name of a column.")


def month_comparison() -> dict:
    """Show any metric as Selected, Previous, Change and % Change, side by side.

    This is a calculation group. It holds no formula of a metric, so Ossie stays the
    only place for those.
    """
    items = [
        ("Selected", "SELECTEDMEASURE()", None),
        ("Previous", PREVIOUS, None),
        ("Change", BOTH_MONTHS + "this_month - last_month)", SIGNED_FORMAT),
        (
            "% Change",
            BOTH_MONTHS + "DIVIDE(this_month - last_month, last_month))",
            f'"{CHANGE_FORMAT}"',
        ),
    ]
    return {
        "name": "month_comparison",
        "description": "Compares any metric with the previous month.",
        "calculationGroup": {
            "calculationItems": [
                {
                    "name": name,
                    "ordinal": position,
                    "expression": formula,
                    **({"formatStringDefinition": {"expression": form}} if form else {}),
                }
                for position, (name, formula, form) in enumerate(items)
            ]
        },
        "columns": [
            {
                "name": "comparison",
                "dataType": "string",
                "sourceColumn": "Name",
                "sortByColumn": "position",
            },
            {
                "name": "position",
                "dataType": "int64",
                "sourceColumn": "Ordinal",
                "isHidden": True,
            },
        ],
        "partitions": [
            {
                "name": "month_comparison",
                "mode": "import",
                "source": {"type": "calculationGroup"},
            }
        ],
    }


def write_json(path: Path, content: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")


def build_model() -> dict:
    # The converter prints what it could not carry over exactly.
    bim = convert_ossie_to_semantic_model(MODEL_FILE.read_text(encoding="utf-8"))

    model = bim["model"]
    place_measures(model)
    check_measures(model)
    bim["compatibilityLevel"] = COMPATIBILITY_LEVEL
    model.pop("expressions", None)
    for table in model["tables"]:
        table["partitions"] = [postgres_partition(p) for p in table["partitions"]]
        for measure in table.get("measures", []):
            measure["formatString"] = number_format(measure["name"])
        if table["name"] == "dim_date":
            # Marks the date table, which month over month needs.
            table["dataCategory"] = "Time"

    model["tables"].append(month_comparison())
    # Power BI requires this for a calculation group: only our metrics can be used.
    model["discourageImplicitMeasures"] = True
    return bim


def main() -> None:
    bim = build_model()
    name = bim["name"]
    semantic_model = PROJECT_DIR / f"{name}.SemanticModel"
    if "--check" in sys.argv:
        if not semantic_model.exists():
            print("No Power BI project here, so there is nothing to compare.")
            return
        current = json.loads((semantic_model / "model.bim").read_text(encoding="utf-8"))
        if current != bim:
            raise SystemExit("The Power BI model is out of date: run build_powerbi.py.")
        print("The Power BI model matches the Ossie file.")
        return

    write_json(semantic_model / "model.bim", bim)
    write_json(semantic_model / "definition.pbism", {"version": "4.0", "settings": {}})

    write_json(
        PROJECT_DIR / f"{name}.pbip",
        {
            "version": "1.0",
            "artifacts": [{"report": {"path": f"{name}.Report"}}],
            "settings": {"enableAutoRecovery": True},
        },
    )

    tables = bim["model"]["tables"]
    measures = sum(len(table.get("measures", [])) for table in tables)
    print(f"Wrote {PROJECT_DIR / name}.pbip: {len(tables)} tables, {measures} metrics.")


if __name__ == "__main__":
    main()
