import pandas as pd
import pytest

from dex import etl_tools
from dex.etl_tools import ETLError, download, find_records, read_table, save_table


@pytest.mark.parametrize("file_format", ["csv", "json", "parquet"])
def test_round_trip(tmp_path, monkeypatch, file_format):
    monkeypatch.setattr(etl_tools, "DATA_DIR", tmp_path)
    df = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    assert read_table(save_table(df, "out", "t", file_format)).equals(df)


def test_files_are_never_overwritten_and_stay_in_the_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(etl_tools, "DATA_DIR", tmp_path)
    df = pd.DataFrame({"a": [1]})
    paths = [save_table(df, "out", name, "csv") for name in ("t", "t", "../../escape")]
    assert paths[0] != paths[1]
    assert all(p.parent == tmp_path / "out" for p in paths)


def test_records_are_found_under_any_key():
    assert find_records({"count": 2, "results": [{"a": 1}, {"a": 2}]}) == [{"a": 1}, {"a": 2}]
    assert find_records({"a": 1}) == [{"a": 1}]


def test_only_web_addresses_are_downloaded():
    with pytest.raises(ETLError):
        download("file:///etc/passwd")
