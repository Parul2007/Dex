"""Reading, downloading and saving tables."""

from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import requests

from dex.config import DATA_DIR

FORMATS = ("csv", "json", "parquet")
MAX_BYTES = 50_000_000


class ETLError(ValueError):
    """A problem the user can act on."""


def read_table(path: str) -> pd.DataFrame:
    file = Path(path)
    if not file.is_file():
        raise ETLError(f"file not found: {path}")
    if file.suffix == ".csv":
        return pd.read_csv(file)
    if file.suffix == ".json":
        try:
            return pd.read_json(file, lines=True)
        except ValueError:
            return pd.read_json(file)
    if file.suffix == ".parquet":
        return pd.read_parquet(file)
    raise ETLError(f"unsupported file type: {file.suffix or 'none'}. Use {', '.join(FORMATS)}")


def save_table(df: pd.DataFrame, folder: str, name: str, file_format: str) -> Path:
    """Save under the data folder and return the path. An existing file gets a number, never overwritten."""
    file_format = file_format.lower().lstrip(".")
    if file_format not in FORMATS:
        raise ETLError(f"unsupported format: {file_format}. Use {', '.join(FORMATS)}")

    target = DATA_DIR / folder
    target.mkdir(parents=True, exist_ok=True)
    stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in Path(name).stem) or "table"
    path, number = target / f"{stem}.{file_format}", 2
    while path.exists():
        path, number = target / f"{stem}_{number}.{file_format}", number + 1

    if file_format == "csv":
        df.to_csv(path, index=False)
    elif file_format == "json":
        df.to_json(path, orient="records", lines=True, date_format="iso")
    else:
        df.to_parquet(path, index=False)
    return path


def find_records(data) -> list:
    """The list of records in an API reply, whichever key it sits under."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        lists = [v for v in data.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
        if lists:
            return max(lists, key=len)
        nested = [find_records(v) for v in data.values() if isinstance(v, dict)]
        found = max(nested, key=len, default=[])
        return found if len(found) > 1 else [data]
    raise ETLError("the API reply holds no records")


def download(url: str) -> pd.DataFrame:
    if urlparse(url).scheme not in ("http", "https"):
        raise ETLError("only http and https addresses can be downloaded")
    try:
        with requests.get(url, timeout=30, stream=True) as response:
            response.raise_for_status()
            body = response.raw.read(MAX_BYTES + 1, decode_content=True)
            if len(body) > MAX_BYTES:
                raise ETLError("the reply is larger than 50 MB")
            response._content = body
            data = response.json()
    except requests.exceptions.JSONDecodeError as exc:
        raise ETLError("the address did not return JSON") from exc
    except requests.RequestException as exc:
        raise ETLError(f"download failed: {exc}") from exc
    return pd.json_normalize(find_records(data))
