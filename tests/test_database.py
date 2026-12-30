"""Needs the sample database (dex --seed). Skipped when it can't be reached."""

import psycopg2
import pytest

from dex import database

try:
    database.connect().close()
except psycopg2.OperationalError:
    pytest.skip("no database", allow_module_level=True)


def test_schema_has_keys_and_choices_but_no_personal_values():
    text = database.describe_schema()
    assert "references users" in text and "one of" in text
    _, rows = database.run_query("SELECT email, phone FROM users LIMIT 50")
    assert not any(value in text for row in rows for value in row)


def test_rows_are_capped():
    _, rows = database.run_query("SELECT * FROM rides")
    assert len(rows) == database.MAX_ROWS


def test_session_is_read_only(monkeypatch):
    monkeypatch.setattr(database, "check", lambda sql: sql)  # as if the guard had missed it
    with pytest.raises(psycopg2.errors.ReadOnlySqlTransaction):
        database.run_query("DELETE FROM ratings")
