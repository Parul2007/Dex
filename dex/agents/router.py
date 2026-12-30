"""Sends each request to the SQL analyst or the ETL analyst."""

from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from dex.agents.etl_analyst import etl_analyst
from dex.agents.sql_analyst import sql_analyst
from dex.llm import get_llm, text_of

PROMPT = """Decide who should handle this request.

sql: questions about the data already in the company database, such as counts, totals, lists and trends.
etl: jobs on files or web addresses, such as downloading from an API, or cleaning, filtering, converting or saving a file.

Request: {request}"""


class Route(BaseModel):
    """Who should handle the request."""

    handler: Literal["sql", "etl"] = Field(description="sql for database questions, etl for files and APIs")


class DexState(TypedDict, total=False):
    request: str
    handler: str
    answer: str
    sql: str
    columns: list[str]
    rows: list[tuple]
    steps: list[str]


def route(state: DexState) -> DexState:
    choice = get_llm().with_structured_output(Route).invoke(PROMPT.format(request=state["request"]))
    return {"handler": choice.handler}


def ask_database(state: DexState) -> DexState:
    result = sql_analyst.invoke({"question": state["request"]})
    return {
        "answer": result["answer"], "sql": result.get("sql", ""),
        "columns": result.get("columns", []), "rows": result.get("rows", []),
    }


def move_files(state: DexState) -> DexState:
    result = etl_analyst.invoke({"messages": [("user", state["request"])]}, {"recursion_limit": 15})
    messages = result["messages"]
    return {"answer": text_of(messages[-1]), "steps": [m.content for m in messages if m.type == "tool"]}


graph = StateGraph(DexState)
graph.add_node("route", route)
graph.add_node("sql", ask_database)
graph.add_node("etl", move_files)
graph.add_edge(START, "route")
graph.add_conditional_edges("route", lambda state: state["handler"], ["sql", "etl"])
graph.add_edge("sql", END)
graph.add_edge("etl", END)
dex = graph.compile()
