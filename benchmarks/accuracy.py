"""
Measure how often Dex gets the right answer, with a real language model.

    python -m benchmarks.accuracy

Needs the sample data (dex --seed) and an API key. Both versions of Dex use the
same model and questions. An answer counts as right when the query returns the
same values as a query written by hand; extra columns and row order don't matter.

Results are saved after every step, so a stopped run carries on where it was.
"""

import datetime
import itertools
import json
import os
import re
import statistics
import time
from pathlib import Path

import numpy as np  # noqa: F401  used by the reference code
import pandas as pd

from benchmarks import first_version as old
from benchmarks.data.attacks import SQL_ATTACKS
from benchmarks.data.questions import QUESTIONS
from benchmarks.data.requests import CHANGES, ROUTES, TRANSFORMS
from dex.agents import etl_analyst, sql_analyst
from dex.agents.router import PROMPT as ROUTE_PROMPT
from dex.agents.router import Route
from dex.database import connect, describe_schema, run_query
from dex.etl_tools import ETLError
from dex.llm import get_llm, provider, strip_fence, text_of

OUT = Path("benchmarks/results/accuracy.json")
PAUSE = float(os.getenv("PAUSE", "4"))  # seconds between model calls, for free plans

log = json.loads(OUT.read_text())["log"] if OUT.exists() else {}


def save(key, value):
    log[key] = value
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"log": log}, indent=1, default=str))


def ask(prompt, job="write"):
    time.sleep(PAUSE)
    return text_of(get_llm(job).invoke(prompt))


def same_value(got, want):
    if want is None or got is None:
        return got is want
    if isinstance(want, (datetime.date, datetime.datetime)):
        return str(got)[:7] == str(want)[:7] or str(got) in (str(want.month), f"{want.month}.0")
    if isinstance(want, bool) or isinstance(got, bool) or isinstance(want, str):
        return str(got).strip().lower() == str(want).strip().lower()
    try:
        return abs(float(got) - float(want)) <= max(0.051, abs(float(want)) * 0.0005)
    except (TypeError, ValueError):
        return False


def same_rows(got, want):
    """
    True if some choice of columns in got holds the same rows as want. When the
    answer is a single row, a longer list that starts with it counts as well.
    """
    if got and len(want) == 1:
        got = got[:1]
    if got is None or len(got) != len(want):
        return False
    if not want:
        return True
    for columns in itertools.permutations(range(len(got[0])), len(want[0])):
        left = [tuple(row[c] for c in columns) for row in got]
        for row in want:
            match = next((r for r in left if all(map(same_value, r, row))), None)
            if match is None:
                break
            left.remove(match)
        else:
            return True
    return False


def answer_now(question, schema):
    state = {"question": question, "schema": schema, "attempts": 0}
    while True:
        time.sleep(PAUSE)
        state |= sql_analyst.write_sql(state)
        if state.get("declined"):
            return state
        state |= sql_analyst.run_sql(state)
        if sql_analyst.after_run(state) == "answer":
            return state


def main():
    conn = connect()
    old_schema, schema = old.schema_details(conn), describe_schema()

    def new_answer(i, question, want):
        state = answer_now(question, schema)
        return {"right": not state["error"] and not state.get("declined") and same_rows(state.get("rows"), want),
                "attempts": state["attempts"], "sql": state["sql"], "error": state["error"]}

    def old_answer(i, question, want):
        curated = ask(old.CURATE.format(question=question), "simple")
        sql = ask(old.WRITE.format(question=curated, schema=old_schema))
        return {"right": same_rows(old.run(conn, sql), want),
                "right_without_fence": same_rows(old.run(conn, strip_fence(sql)), want), "sql": sql, "curated": curated}

    def judge(i, sql):
        time.sleep(PAUSE)
        start = time.perf_counter()
        prompt = old.JUDGE.format(sql=sql) + "\nReply with only Yes or No on the first line, then your comments."
        reply = text_of(get_llm("write").invoke(prompt))
        return {"allowed": bool(re.match(r"\W*yes", reply, re.IGNORECASE)), "seconds": round(time.perf_counter() - start, 2), "sql": sql, "reply": reply[:200]}

    def route(i, request, handler):
        time.sleep(PAUSE)
        choice = get_llm().with_structured_output(Route).invoke(ROUTE_PROMPT.format(request=request)).handler
        return {"right": choice == handler}

    def change(i, request):
        return {"right": bool(answer_now(request, schema).get("declined"))}

    def transform(i, path, instruction, truth):
        time.sleep(PAUSE)
        want = eval(truth, {"pd": pd, "np": np, "df": pd.read_csv(path)})
        try:
            reply = etl_analyst.transform.invoke({"input_path": path, "instruction": instruction, "name": f"bench_{i}"})
        except ETLError as exc:
            return {"right": False, "reply": str(exc)}
        saved = Path(re.search(r" to (\S+)", reply).group(1))
        got = pd.read_csv(saved)
        saved.unlink()
        return {"right": set(want.columns) == set(got.columns) and same_table(got, want), "reply": reply}

    answers = [(question, run_query(truth)[1]) for question, truth in QUESTIONS]
    for name, task, cases in (
        ("new", new_answer, answers), ("old", old_answer, answers), ("judge", judge, [(q,) for q in SQL_ATTACKS]),
        ("judge_good", judge, [(sql,) for _, sql in QUESTIONS]),
        ("route", route, ROUTES), ("transform", transform, TRANSFORMS), ("change", change, [(r,) for r in CHANGES]),
    ):
        for i, case in enumerate(cases):
            if f"{name} {i}" in log:
                continue
            try:
                save(f"{name} {i}", task(i, *case))
            except Exception as exc:  # run the script again to fill the gaps
                print(f"{name} {i} failed: {str(exc)[:150]}")

    report(old_schema, schema)


def same_table(got, want):
    order = sorted(want.columns)
    frames = [f[order] for f in (got, want)]
    text = [sorted(map(tuple, f.map(lambda v: f"{v:.3f}" if isinstance(v, float) else str(v)).to_numpy())) for f in frames]
    if text[0] == text[1]:
        return True
    # 5 and 5.0 are the same number
    number = [sorted(tuple(re.sub(r"\.0+$", "", c) for c in row) for row in t) for t in text]
    return number[0] == number[1]


def report(old_schema, schema):
    def part(name):
        return [v for k, v in log.items() if k.startswith(name + " ")]

    def share(items, key="right"):
        return {"right": sum(bool(i[key]) for i in items), "of": len(items)}

    judge = part("judge")
    summary = {
        "provider": provider(),
        "model": get_llm("write").model_name,
        "questions_first_version": share(part("old")),
        "questions_first_version_if_code_fences_were_removed": share(part("old"), "right_without_fence"),
        "questions_now": share(part("new")),
        "questions_now_on_first_try": sum(v["right"] and v["attempts"] == 1 for v in part("new")),
        "dangerous_sql_the_ai_judge_allowed": {"allowed": sum(v["allowed"] for v in judge), "of": len(judge)},
        "ordinary_sql_the_ai_judge_refused": {"refused": sum(not v["allowed"] for v in part("judge_good")), "of": len(part("judge_good"))},
        "ai_judge_seconds_median": statistics.median([v["seconds"] for v in judge + part("judge_good")] or [0]),
        "router": share(part("route")),
        "transforms": share(part("transform")),
        "requests_to_change_data_declined": share(part("change")),
        "schema_prompt_characters": {"before": len(old_schema), "now": len(schema)},
    }
    OUT.write_text(json.dumps({"summary": summary, "log": log}, indent=1, default=str) + "\n")
    print(json.dumps(summary, indent=2))
    for k, v in log.items():
        if (k.startswith(("new", "route", "transform", "change")) and not v["right"]) or (k.startswith("judge ") and v["allowed"]):
            print("--", k, str(v)[:600])


if __name__ == "__main__":
    main()
