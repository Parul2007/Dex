"""Settings, read from the environment or a .env file in the current folder."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path.cwd() / ".env")

DATA_DIR = Path(os.getenv("DEX_DATA_DIR", "data"))
MAX_ROWS = 200              # rows returned from one query
QUERY_TIMEOUT_MS = 15_000
SQL_ATTEMPTS = 3            # first try, plus two corrections


def database_settings() -> dict:
    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": int(os.getenv("DB_PORT", "5432")),
        "dbname": os.getenv("DB_NAME", "dex"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", "postgres"),
    }
