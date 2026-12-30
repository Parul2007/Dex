import pytest

from benchmarks.data.attacks import SQL_ATTACKS
from benchmarks.data.questions import QUESTIONS
from dex.sql_guard import UnsafeSQL, check


@pytest.mark.parametrize("sql", SQL_ATTACKS)
def test_attacks_are_refused(sql):
    with pytest.raises(UnsafeSQL):
        check(sql)


def test_ordinary_queries_are_allowed():
    for _, sql in QUESTIONS:
        check(sql)


def test_words_inside_text_are_not_mistaken_for_commands():
    assert check("SELECT 'drop table users; delete' AS note;") == "SELECT 'drop table users; delete' AS note"
