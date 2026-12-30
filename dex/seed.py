"""Fills the database with the sample ride-sharing data in data/."""

from psycopg2 import sql

from dex.config import DATA_DIR
from dex.database import connect

TABLES = ["users", "vehicles", "rides", "payments", "ratings"]


class NotEmptyError(RuntimeError):
    pass


def seed(console) -> None:
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute((DATA_DIR / "schema.sql").read_text(encoding="utf-8"))
            for table in TABLES:
                cur.execute(sql.SQL("SELECT EXISTS (SELECT 1 FROM {})").format(sql.Identifier(table)))
                if cur.fetchone()[0]:
                    raise NotEmptyError(f"table {table} already has data, so nothing was changed")
            for table in TABLES:
                with open(DATA_DIR / f"{table}.csv", encoding="utf-8") as file:
                    columns = sql.SQL(", ").join(map(sql.Identifier, file.readline().strip().split(",")))
                    file.seek(0)
                    cur.copy_expert(
                        sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE, NULL '')").format(sql.Identifier(table), columns),
                        file,
                    )
                console.print(f"{table:<10}{cur.rowcount:>8,} rows")
            cur.execute("ANALYZE")
    finally:
        conn.close()
    console.print("[green]Sample data loaded[/green]")
