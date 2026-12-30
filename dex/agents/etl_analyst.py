"""Downloads and reshapes files by calling two tools."""

from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from dex.etl_tools import ETLError, download, read_table, save_table
from dex.llm import get_llm, strip_fence, text_of
from dex.sandbox import UnsafeCode, run_transform

ATTEMPTS = 3
CODE_MARK = "\n\nCode used:\n"  # what follows is for the user, not the model

SYSTEM = """You move and reshape data files with your tools.
Call extract to download data from an API, and transform to change a file.
Use the path that extract returns when a transform should follow it.
When everything asked for is done, reply in one or two sentences with the saved path."""

CODE_PROMPT = """Write a Python function transform(df) that returns a new pandas DataFrame.

Task: {instruction}

df has {rows} rows. Column types:
{types}
First rows:
{head}

Rules:
- pandas is available as pd and numpy as np.
- Don't read or write files. Dex loads df and saves what you return.
- Reply with the code only."""


def describe(df) -> str:
    names = ", ".join(map(str, df.columns[:12])) + (", ..." if len(df.columns) > 12 else "")
    return f"{len(df)} rows with columns {names}"


@tool
def extract(url: str, name: str, file_format: str = "csv") -> str:
    """Download JSON records from an API and save them as a table in data/extract.

    Args:
        url: The API address.
        name: A short file name, without an extension.
        file_format: csv, json or parquet.
    """
    df = download(url)
    path = save_table(df, "extract", name, file_format)
    return f"Saved {describe(df)} to {path}"


@tool
def transform(input_path: str, instruction: str, name: str, file_format: str = "csv") -> str:
    """Filter, clean, join columns, group or otherwise change a file, and save the result in data/transform.

    Args:
        input_path: The csv, json or parquet file to start from.
        instruction: What to do, in plain English, with every detail the user gave.
        name: A short file name for the result, without an extension.
        file_format: csv, json or parquet.
    """
    df = read_table(input_path)
    prompt = CODE_PROMPT.format(
        instruction=instruction, rows=len(df), types=df.dtypes.to_string(), head=df.head(3).to_string()
    )
    problem = ""
    for _ in range(ATTEMPTS):
        code = strip_fence(text_of(get_llm("write").invoke(prompt + problem)))
        try:
            result = run_transform(code, df)
        except (UnsafeCode, RuntimeError) as exc:
            problem = f"\n\nYour last code failed.\nCode:\n{code}\nError: {exc}\nCorrect it."
            continue
        path = save_table(result, "transform", name, file_format)
        return f"Saved {describe(result)} to {path}{CODE_MARK}{code}"
    raise ETLError(f"the transformation failed {ATTEMPTS} times.{problem.split('Error:')[-1].removesuffix('Correct it.')}")


TOOLS = {t.name: t for t in (extract, transform)}


class ETLState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


def think(state: ETLState) -> ETLState:
    """
    Finished steps go back to the model as plain text, not as tool messages. Gemini 3
    refuses a tool call that is sent back without its signature, which LangChain's
    OpenAI client drops.
    """
    request = state["messages"][0]
    calls = {c["id"]: c for m in state["messages"] if m.type == "ai" for c in m.tool_calls}
    steps = [(calls[m.tool_call_id], m.text.partition(CODE_MARK)[0]) for m in state["messages"] if m.type == "tool"]
    prompt = [SystemMessage(SYSTEM), request]
    if steps:
        done = "\n".join(f"{i}. {call['name']} {call['args']}\n   Result: {result}" for i, (call, result) in enumerate(steps, 1))
        text = (
            f"{request.text}\n\nSteps already done:\n{done}\n\n"
            "If this covers the request, reply with the result and call no tool. Otherwise do only what is missing."
        )
        prompt = [SystemMessage(SYSTEM), HumanMessage(text)]
    llm = get_llm("write").bind_tools(list(TOOLS.values()))
    return {"messages": [llm.invoke(prompt)]}


def use_tools(state: ETLState) -> ETLState:
    results = []
    for call in state["messages"][-1].tool_calls:
        try:
            content = TOOLS[call["name"]].invoke(call["args"])
        except Exception as exc:  # the model reads the reason and can try something else
            content = f"Error: {exc}"
        results.append(ToolMessage(content=content, tool_call_id=call["id"]))
    return {"messages": results}


def after_thinking(state: ETLState) -> str:
    return "use_tools" if state["messages"][-1].tool_calls else END


graph = StateGraph(ETLState)
graph.add_node("think", think)
graph.add_node("use_tools", use_tools)
graph.add_edge(START, "think")
graph.add_conditional_edges("think", after_thinking, ["use_tools", END])
graph.add_edge("use_tools", "think")
etl_analyst = graph.compile()
