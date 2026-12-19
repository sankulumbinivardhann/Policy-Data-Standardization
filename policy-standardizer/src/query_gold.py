# Owner: Member 3 | Layer: Gold | Purpose: run the standard gold-layer checks from sql/gold_queries.sql.
"""Usage:
  python -m src.query_gold                      list the available checks
  python -m src.query_gold latest_run_summary   run one check
  python -m src.query_gold find_policy --policy-id P1013
  python -m src.query_gold --all                run every check (except find_policy)
  python -m src.query_gold --all --image        also save each result as a PNG table in query_results/
Add --db sqlite|postgres to override DB_MODE from .env."""

import argparse
import os

from src import db_loader, settings

QUERIES_PATH = os.path.join(os.path.dirname(__file__), "..", "sql", "gold_queries.sql")
IMAGE_DIR = "query_results"
MAX_IMAGE_ROWS = 40  # longer results are cut in the image (the console table shows everything)
MAX_CELL_CHARS = 70  # long values (e.g. raw_record) are shortened so the image stays readable


def load_queries(path: str = QUERIES_PATH) -> dict[str, dict]:
    """Split the SQL file into {name: {"description": ..., "sql": ...}} using the "-- name:" markers."""
    queries, current = {}, None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("-- name:"):
                current = line.split(":", 1)[1].strip()
                queries[current] = {"description": "", "sql": ""}
            elif current and line.startswith("--") and not queries[current]["sql"]:
                queries[current]["description"] += line.lstrip("- ").strip()  # comment right after the name
            elif current:
                queries[current]["sql"] += line
    return queries


def run_query(conn, sql: str, policy_id: str | None = None) -> tuple[list[str], list[tuple]]:
    """Run one query and return (column names, rows). ":policy_id" becomes a safe SQL parameter."""
    params = ()
    if ":policy_id" in sql:
        if not policy_id:
            raise ValueError("this check needs --policy-id")
        params = (policy_id,) * sql.count(":policy_id")
        sql = sql.replace(":policy_id", db_loader.placeholder(conn))
    cur = conn.cursor()
    cur.execute(sql.strip().rstrip(";"), params)
    return [col[0] for col in cur.description], cur.fetchall()


def format_table(columns: list[str], rows: list[tuple], max_width: int = 60) -> str:
    """A plain fixed-width text table; long values are cut so the table stays readable."""
    if not rows:
        return "(no rows)"
    text = [[str(v)[:max_width] if v is not None else "" for v in row] for row in rows]
    widths = [max(len(col), *(len(r[i]) for r in text)) for i, col in enumerate(columns)]
    line = lambda values: "  ".join(v.ljust(w) for v, w in zip(values, widths))
    return "\n".join([line(columns), line(["-" * w for w in widths])] + [line(r) for r in text]
                     + [f"({len(rows)} rows)"])


def shorten(value) -> str:
    """Text for one image cell: empty for NULL, cut with "..." when longer than MAX_CELL_CHARS."""
    text = "" if value is None else str(value)
    return text if len(text) <= MAX_CELL_CHARS else text[:MAX_CELL_CHARS - 3] + "..."


def save_table_image(name: str, description: str, columns: list[str], rows: list[tuple]) -> str:
    """Draw the result as a table and save it as query_results/<name>.png. Returns the file path."""
    import matplotlib
    matplotlib.use("Agg")  # draw to a file, no window needed (also works on EC2)
    import matplotlib.pyplot as plt

    shown = rows[:MAX_IMAGE_ROWS]
    cells = [[shorten(v) for v in row] for row in shown] or [["(no rows)"] + [""] * (len(columns) - 1)]
    # Height grows with the number of rows, so there is no empty space under the table
    fig, ax = plt.subplots(figsize=(max(8, 1.9 * len(columns)), 0.55 + 0.25 * (len(cells) + 1)))
    ax.axis("off")
    table = ax.table(cellText=cells, colLabels=columns, loc="center", cellLoc="left", colLoc="left")
    table.auto_set_font_size(False)
    table.set_fontsize(8.5)
    table.auto_set_column_width(list(range(len(columns))))
    for (row, _), cell in table.get_celld().items():
        cell.set_edgecolor("#d0d7de")
        cell.PAD = 0.03  # same small left padding in every column
        if row == 0:  # header row
            cell.set_text_props(weight="bold", color="white")
            cell.set_facecolor("#1f4e79")
        elif row % 2 == 0:
            cell.set_facecolor("#f2f6fa")
    note = f"  (first {MAX_IMAGE_ROWS} of {len(rows)} rows)" if len(rows) > MAX_IMAGE_ROWS else f"  ({len(rows)} rows)"
    ax.set_title(f"{name}{note}\n{description}", fontsize=10, loc="left", pad=8)
    os.makedirs(IMAGE_DIR, exist_ok=True)
    path = os.path.join(IMAGE_DIR, f"{name}.png")
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return path


def print_check(conn, name: str, query: dict, policy_id: str | None, image: bool = False) -> None:
    """Run one named check, print its result table and optionally save it as an image."""
    print(f"\n=== {name}: {query['description']}")
    columns, rows = run_query(conn, query["sql"], policy_id)
    print(format_table(columns, rows))
    if image:
        print("image saved:", save_table_image(name, query["description"], columns, rows))


def main() -> None:
    """Parse arguments, connect to the gold database and run the requested checks."""
    parser = argparse.ArgumentParser(description="Run standard checks on the gold layer")
    parser.add_argument("name", nargs="?", help="check to run (leave out to list them)")
    parser.add_argument("--all", action="store_true", help="run every check except find_policy")
    parser.add_argument("--policy-id", help="policy ID for the find_policy check")
    parser.add_argument("--db", choices=["sqlite", "postgres"], help="override DB_MODE")
    parser.add_argument("--image", action="store_true", help=f"also save each result as a PNG in {IMAGE_DIR}/")
    args = parser.parse_args()
    queries = load_queries()
    if not args.name and not args.all:
        for name, query in queries.items():
            print(f"{name:<24} {query['description']}")
        return
    if args.name and args.name not in queries:
        parser.error(f"unknown check '{args.name}'. Run without arguments to list them.")
    names = [n for n in queries if n != "find_policy"] if args.all else [args.name]
    conn = db_loader.get_connection(args.db or settings.DB_MODE)
    try:
        for name in names:
            print_check(conn, name, queries[name], args.policy_id, args.image)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
