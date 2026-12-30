"""The dex command."""

import argparse
import sys

from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

console = Console()
MAX_ROWS, MAX_COLUMNS = 20, 7  # shown on screen


def text(value) -> str:
    if value is None:
        return ""
    return str(round(value, 4)) if isinstance(value, float) else str(value)


def show(result: dict, verbose: bool) -> None:
    if result.get("sql"):
        console.print(Syntax(result["sql"], "sql", theme="ansi_dark", background_color="default", word_wrap=True))
    if result.get("rows"):
        table = Table(header_style="bold")
        for column in result["columns"][:MAX_COLUMNS]:
            table.add_column(column)
        for row in result["rows"][:MAX_ROWS]:
            table.add_row(*(text(v) for v in row[:MAX_COLUMNS]))
        console.print(table)
        if len(result["rows"]) > MAX_ROWS or len(result["columns"]) > MAX_COLUMNS:
            rows, columns = min(len(result["rows"]), MAX_ROWS), min(len(result["columns"]), MAX_COLUMNS)
            console.print(f"[dim]Showing {rows} of {len(result['rows'])} rows and {columns} of {len(result['columns'])} columns[/dim]", highlight=False)
    for step in result.get("steps", []):
        summary, _, code = step.partition("\n\nCode used:\n")
        console.print(f"[green]>[/green] {summary}")
        if code and verbose:
            console.print(Syntax(code, "python", theme="ansi_dark", background_color="default", word_wrap=True))
    console.print(Panel(result["answer"], title="Dex", title_align="left", border_style="green"))


def ask(request: str, verbose: bool) -> None:
    from dex.agents.router import dex

    with console.status("Thinking"):
        result = dex.invoke({"request": request})
    show(result, verbose)


def main() -> int:
    parser = argparse.ArgumentParser(prog="dex", description="Ask about your database, or move data between files, in plain English.")
    parser.add_argument("request", nargs="*", help='for example: dex "how many rides were cancelled?". Leave empty to chat.')
    parser.add_argument("-v", "--verbose", action="store_true", help="also show the pandas code that ran")
    parser.add_argument("--seed", action="store_true", help="fill the database with the sample ride-sharing data, then stop")
    parser.add_argument("--check", metavar="SQL", help="say whether a query would be allowed, without running it")
    args = parser.parse_args()

    try:
        if args.check:
            from dex.sql_guard import UnsafeSQL, check

            try:
                check(args.check)
            except UnsafeSQL as exc:
                console.print(f"[red]Blocked:[/red] {exc}")
                return 1
            console.print("[green]Allowed[/green]")
        elif args.seed:
            from dex.seed import seed

            seed(console)
        elif args.request:
            ask(" ".join(args.request), args.verbose)
        else:
            console.print("Ask a question, or press Ctrl+C to leave.")
            while True:
                request = console.input("[bold green]>[/bold green] ").strip()
                if request:
                    ask(request, args.verbose)
    except (KeyboardInterrupt, EOFError):
        console.print()
    except Exception as exc:
        console.print(f"[red]{type(exc).__name__}:[/red] {str(exc).strip()}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
