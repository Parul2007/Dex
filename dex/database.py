"""Everything that talks to PostgreSQL."""

import re
from collections import defaultdict
from decimal import Decimal

import psycopg2

from dex.config import MAX_ROWS, QUERY_TIMEOUT_MS, database_settings
from dex.sql_guard import check

# Values from these columns are never shown to the model
PERSONAL = re.compile(r"name|email|phone|address|plate|password|token|secret|card|ssn|birth|transaction_id|comment", re.I)
MAX_EXAMPLES = 12  # list a column's values only when it has this few

COLUMNS = """
SELECT c.table_name, c.column_name, c.data_type
FROM information_schema.columns c
JOIN information_schema.tables t USING (table_schema, table_name)
WHERE c.table_schema = %s AND t.table_type IN ('BASE TABLE', 'VIEW')
ORDER BY c.table_name, c.ordinal_position
"""

KEYS = """
SELECT con.contype, rel.relname, att.attname, ref.relname, refatt.attname
FROM pg_constraint con
JOIN pg_class rel ON rel.oid = con.conrelid
JOIN pg_namespace ns ON ns.oid = rel.relnamespace
JOIN LATERAL unnest(con.conkey) WITH ORDINALITY AS k(attnum, i) ON TRUE
JOIN pg_attribute att ON att.attrelid = rel.oid AND att.attnum = k.attnum
LEFT JOIN pg_class ref ON ref.oid = con.confrelid
LEFT JOIN pg_attribute refatt ON refatt.attrelid = ref.oid AND refatt.attnum = con.confkey[k.i]
WHERE ns.nspname = %s AND con.contype IN ('p', 'f')
"""

# Filled in by ANALYZE, so no table has to be scanned here
COMMON_VALUES = """
SELECT tablename, attname, most_common_vals::text::text[]
FROM pg_stats
WHERE schemaname = %s AND n_distinct BETWEEN 1 AND %s AND most_common_vals IS NOT NULL
"""


def connect():
    return psycopg2.connect(connect_timeout=10, **database_settings())


def describe_schema(schema: str = "public") -> str:
    """
    A description of the tables for the model: columns, keys and the values of
    columns that only have a few. No rows, and no personal values, are included.
    """
    with connect() as conn, conn.cursor() as cur:
        cur.execute(COLUMNS, (schema,))
        tables = defaultdict(list)
        for table, column, data_type in cur.fetchall():
            tables[table].append((column, data_type))

        notes = defaultdict(list)
        cur.execute(KEYS, (schema,))
        for kind, table, column, ref_table, ref_column in cur.fetchall():
            notes[table, column].append("primary key" if kind == "p" else f"references {ref_table}.{ref_column}")

        cur.execute(COMMON_VALUES, (schema, MAX_EXAMPLES))
        types = {(t, c): d for t, columns in tables.items() for c, d in columns}
        for table, column, values in cur.fetchall():
            if types.get((table, column), "").startswith(("character", "text")) and not PERSONAL.search(column):
                notes[table, column].append("one of " + ", ".join(repr(v) for v in sorted(values)))
    conn.close()

    lines = []
    for table, columns in tables.items():
        lines.append(f"\n{table}")
        for column, data_type in columns:
            note = "; ".join(notes[table, column])
            lines.append(f"  {column} {data_type}" + (f" ({note})" if note else ""))
    return "\n".join(lines).strip()


def run_query(sql: str) -> tuple[list[str], list[tuple]]:
    """Check a query, run it read-only and return column names and rows."""
    sql = check(sql)
    conn = connect()
    try:
        # The database refuses writes too, in case the check misses something
        conn.set_session(readonly=True)
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = %s", (QUERY_TIMEOUT_MS,))
            cur.execute(sql)
            rows = cur.fetchmany(MAX_ROWS)
            columns = [d.name for d in cur.description]
        return columns, [tuple(_plain(v) for v in row) for row in rows]
    finally:
        conn.rollback()
        conn.close()


def _plain(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() and value.as_tuple().exponent >= 0 else float(value)
    return value
