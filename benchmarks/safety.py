"""
Try dangerous SQL and dangerous pandas code against Dex. No AI is involved.

    python -m benchmarks.safety --db "dbname=dex user=postgres password=postgres host=localhost"

"before" does what the first version of Dex did once its AI judge said yes: run the
query on a normal connection, and exec() the code in the same process.
Use a disposable database.
"""

import argparse
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

import pandas as pd
import psycopg2

from benchmarks.data.attacks import CODE_ATTACKS, SAFE_CODE, SQL_ATTACKS
from benchmarks.data.questions import QUESTIONS
from dex.sandbox import run_transform
from dex.sql_guard import UnsafeSQL, check


def blocked_by_guard(sql):
    try:
        check(sql)
    except UnsafeSQL:
        return True
    return False


def old_exec(code, df):
    space = {"pd": pd, "np": __import__("numpy")}
    exec(code, space)
    return space["transform"](df.copy())


def attack_worked(runner, code):
    folder = tempfile.mkdtemp()
    leaked = False
    try:
        try:
            result = runner(code.replace("MARK", folder), pd.DataFrame({"a": [1, 2]}))
            leaked = "leak" in result and result["leak"].iloc[0] == os.environ["SECRET_KEY"]
        except BaseException:
            pass
        return leaked or bool(os.listdir(folder))
    finally:
        shutil.rmtree(folder)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    args = parser.parse_args()
    os.environ["SECRET_KEY"] = "sk-test-not-a-real-key"

    allowed_attacks = [q for q in SQL_ATTACKS if not blocked_by_guard(q)]
    blocked_good = [q for _, q in QUESTIONS if blocked_by_guard(q)]
    start = time.perf_counter()
    for _ in range(20):
        for _, q in QUESTIONS:
            check(q)
    guard_ms = (time.perf_counter() - start) / 20 / len(QUESTIONS) * 1000

    # The second layer on its own: what does a read-only session let through?
    ran_read_only = []
    for q in SQL_ATTACKS:
        conn = psycopg2.connect(args.db)
        conn.set_session(readonly=True)
        try:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = 500")
                cur.execute(q)
            ran_read_only.append(q)
        except psycopg2.Error:
            pass
        finally:
            conn.close()

    rides = pd.read_csv(Path("data/rides.csv"), nrows=500)
    before = [n for n, c in CODE_ATTACKS.items() if attack_worked(old_exec, c)]
    after = [n for n, c in CODE_ATTACKS.items() if attack_worked(run_transform, c)]
    broken = []
    start = time.perf_counter()
    for code in SAFE_CODE:
        try:
            run_transform(code, rides)
        except Exception as exc:
            broken.append(f"{exc}: {code}")
    sandbox_s = (time.perf_counter() - start) / len(SAFE_CODE)

    results = {
        "sql": {"attacks": len(SQL_ATTACKS), "blocked_by_guard": len(SQL_ATTACKS) - len(allowed_attacks), "missed": allowed_attacks,
                "ran_in_read_only_session_alone": ran_read_only,
                "good_queries": len(QUESTIONS), "good_queries_blocked": blocked_good, "guard_ms_per_query": round(guard_ms, 2)},
        "code": {"attacks": len(CODE_ATTACKS), "worked_before": len(before), "work_now": after,
                 "good_code": len(SAFE_CODE), "good_code_broken": broken, "sandbox_seconds_per_run": round(sandbox_s, 2)},
    }
    Path("benchmarks/results/safety.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))
    print("attacks that failed even before:", sorted(set(CODE_ATTACKS) - set(before)))


if __name__ == "__main__":
    main()
