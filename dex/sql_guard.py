"""
Decides whether a query may run. Uses a SQL parser, not a language model, so the
answer is the same every time and can't be talked out of its decision by text
inside the query.

This is the first of two layers: the query also runs in a read-only transaction.
"""

import logging

import sqlglot
from sqlglot import exp

logging.getLogger("sqlglot").setLevel(logging.ERROR)  # it warns about statements that are refused anyway


class UnsafeSQL(ValueError):
    pass


# Statements that change something, even when hidden inside a WITH clause
WRITES = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter, exp.TruncateTable,
    exp.Copy, exp.Command, exp.Set, exp.Transaction, exp.Commit, exp.Rollback, exp.Into, exp.Lock, exp.Grant,
)

# Read-only by the letter, but they reach files, other servers, other sessions or settings
BLOCKED_FUNCTIONS = {
    "set_config", "query_to_xml", "database_to_xml", "schema_to_xml", "table_to_xml", "cursor_to_xml",
    "nextval", "setval", "current_setting", "txid_current",
}
BLOCKED_PREFIXES = ("pg_", "lo_", "dblink", "file_fdw", "xpath_table")
ALLOWED_PG = {"pg_typeof"}
BLOCKED_SCHEMAS = {"pg_catalog", "information_schema", "pg_toast"}


def check(sql: str) -> str:
    """Return the query, ready to run, or raise UnsafeSQL with the reason."""
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.SqlglotError as exc:
        raise UnsafeSQL(f"the query could not be parsed: {str(exc).splitlines()[0]}") from exc

    if len(statements) != 1:
        raise UnsafeSQL(f"expected one statement, found {len(statements)}")
    query = statements[0]
    if not isinstance(query, exp.Query):
        raise UnsafeSQL(f"only SELECT queries are allowed, not {query.key.upper()}")

    for node in query.walk():
        if isinstance(node, WRITES):
            raise UnsafeSQL(f"{node.key.upper()} is not allowed")
        if isinstance(node, exp.Table):
            schema, name = node.db.lower(), node.name.lower()
            if schema in BLOCKED_SCHEMAS or name.startswith("pg_"):
                raise UnsafeSQL(f"system table {node.sql()} is not allowed")
        if isinstance(node, exp.Func):
            name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if name in BLOCKED_FUNCTIONS or (name.startswith(BLOCKED_PREFIXES) and name not in ALLOWED_PG):
                raise UnsafeSQL(f"function {name}() is not allowed")

    return sql.strip().rstrip(";")
