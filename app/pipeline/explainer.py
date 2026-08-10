"""Turns rows into a chart hint. Plain heuristics, no LLM call."""


def suggest_chart(columns: list[dict], row_count: int) -> str:
    temporal = any(c["type"] in ("date", "timestamp", "timestamptz") for c in columns)
    categorical = any(c["type"] in ("text", "varchar") for c in columns)
    numeric_count = sum(1 for c in columns if c["type"] in ("int", "numeric", "bigint", "float"))

    if temporal and numeric_count >= 1:
        return "line"
    if categorical and numeric_count >= 1 and row_count <= 12:
        return "bar"
    if row_count == 1 and numeric_count >= 1:
        return "stat"
    return "table"


def infer_columns(rows: list[dict]) -> list[dict]:
    if not rows:
        return []
    sample = rows[0]
    columns = []
    for key, value in sample.items():
        if isinstance(value, bool):
            t = "boolean"
        elif isinstance(value, int):
            t = "int"
        elif isinstance(value, float):
            t = "numeric"
        else:
            t = "text"
        columns.append({"name": key, "type": t})
    return columns
