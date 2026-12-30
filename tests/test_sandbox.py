import pandas as pd
import pytest

from dex.sandbox import UnsafeCode, check_code, run_transform

DF = pd.DataFrame({"city": ["Pune", "Delhi", "Pune"], "fare": [10.0, 20.0, 30.0]})


def test_runs_and_returns_a_table():
    out = run_transform("def transform(df):\n    return df.groupby('city', as_index=False)['fare'].sum()", DF)
    assert out.to_dict("list") == {"city": ["Delhi", "Pune"], "fare": [20.0, 40.0]}


@pytest.mark.parametrize("body", ["import os", "open('/etc/passwd')", "pd.read_csv('x.csv')", "df.to_csv('x.csv')", "().__class__"])
def test_unsafe_code_is_refused(body):
    with pytest.raises(UnsafeCode):
        check_code(f"def transform(df):\n    {body}\n    return df")


def test_transform_must_be_defined():
    with pytest.raises(UnsafeCode):
        check_code("x = 1")


def test_error_in_the_code_is_reported():
    with pytest.raises(RuntimeError, match="KeyError"):
        run_transform("def transform(df):\n    return df['missing']", DF)


def test_endless_loop_is_stopped(monkeypatch):
    monkeypatch.setattr("dex.sandbox.TIMEOUT", 3)
    with pytest.raises(RuntimeError, match="3 seconds"):
        run_transform("def transform(df):\n    while True: pass", DF)


def test_keys_are_not_passed_on(monkeypatch):
    from dex.sandbox import _clean_environment

    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    assert "secret" not in _clean_environment("/tmp").values()
