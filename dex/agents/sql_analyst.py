"""Answers a question by writing, checking and running one SQL query."""

from typing import TypedDict

import psycopg2
from langgraph.graph import END, START, StateGraph

from dex.config import SQL_ATTEMPTS
from dex.database import describe_schema, run_query
from dex.llm import get_llm, strip_fence, text_of
from dex.sql_guard import UnsafeSQL


class SQLState(TypedDict, total=False):
    question: str
    schema: str
    sql: str
    attempts: int
    error: str      # why the last query failed, given to the model for its next try
    blocked: bool   # refused by the guard
    declined: bool  # a request to change data
    columns: list[str]
    rows: list[tuple]
    answer: str


WRITE_PROMPT = """Write one PostgreSQL SELECT query that answers the question.

Rules:
- Use only the tables and columns below, and their exact values.
- Return only the columns the question asks for.
- Limit lists to 10 rows unless the question gives a number or asks for all.
- If the request is to add, change or delete data or tables, reply with only the words READ ONLY.
- Reply with the SQL only.

Tables:
{schema}

Question: {question}"""

FIX_PROMPT = """{first}

Your last query failed.
Query: {sql}
Error: {error}
Write a corrected query. Reply with the SQL only."""

ANSWER_PROMPT = """Answer the question from the query result, in one to three plain sentences.
Don't mention SQL or the database. If the result is empty, say that nothing matched.
The data was only read. Never say that anything was added, changed or deleted.

Question: {question}
Columns: {columns}
Rows{note}: {rows}"""


def load_schema(state: SQLState) -> SQLState:
    return {"schema": describe_schema(), "attempts": 0}


def write_sql(state: SQLState) -> SQLState:
    prompt = WRITE_PROMPT.format(schema=state["schema"], question=state["question"])
    if state.get("error"):
        prompt = FIX_PROMPT.format(first=prompt, sql=state["sql"], error=state["error"])
    sql = strip_fence(text_of(get_llm("write").invoke(prompt)))
    if sql.upper().strip(" .") == "READ ONLY":
        return {"sql": "", "error": "", "declined": True, "attempts": state["attempts"] + 1}
    return {"sql": sql, "attempts": state["attempts"] + 1}


def run_sql(state: SQLState) -> SQLState:
    try:
        columns, rows = run_query(state["sql"])
    except UnsafeSQL as exc:
        return {"error": f"Not allowed: {exc}", "blocked": True}
    except psycopg2.Error as exc:
        return {"error": str(exc).strip(), "blocked": False}
    return {"columns": columns, "rows": rows, "error": "", "blocked": False}


def answer(state: SQLState) -> SQLState:
    # Fixed words: a model asked to describe this once claimed that it had deleted the rows
    if state.get("declined"):
        return {"answer": "I can only read this database, so nothing was changed."}
    if state.get("error"):
        reason = "I only run queries that read data." if state["blocked"] else "I couldn't write a query that works."
        return {"answer": f"{reason} {state['error']}"}
    rows = state["rows"]
    note = f" (first 30 of {len(rows)})" if len(rows) > 30 else ""
    prompt = ANSWER_PROMPT.format(question=state["question"], columns=state["columns"], rows=rows[:30], note=note)
    return {"answer": text_of(get_llm().invoke(prompt))}


def after_write(state: SQLState) -> str:
    return "answer" if state.get("declined") else "run_sql"


def after_run(state: SQLState) -> str:
    return "write_sql" if state["error"] and state["attempts"] < SQL_ATTEMPTS else "answer"


graph = StateGraph(SQLState)
graph.add_node("load_schema", load_schema)
graph.add_node("write_sql", write_sql)
graph.add_node("run_sql", run_sql)
graph.add_node("answer", answer)
graph.add_edge(START, "load_schema")
graph.add_edge("load_schema", "write_sql")
graph.add_conditional_edges("write_sql", after_write, ["run_sql", "answer"])
graph.add_conditional_edges("run_sql", after_run, ["write_sql", "answer"])
graph.add_edge("answer", END)
sql_analyst = graph.compile()
