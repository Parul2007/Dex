"""The graphs, with a scripted model and a stand-in database."""

import psycopg2
import pytest
from langchain_core.messages import AIMessage

from dex.agents import sql_analyst as sql


class Script:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        return reply if isinstance(reply, AIMessage) else AIMessage(reply)


@pytest.fixture
def run(monkeypatch):
    def start(*replies, query=lambda text: (["n"], [(3,)])):
        script = Script(*replies)
        monkeypatch.setattr(sql, "get_llm", lambda job="simple": script)
        monkeypatch.setattr(sql, "describe_schema", lambda: "rides\n  id integer")
        monkeypatch.setattr(sql, "run_query", query)
        return sql.sql_analyst.invoke({"question": "How many rides?"}), script

    return start


def test_answers_a_question(run):
    result, _ = run("```sql\nSELECT count(*) AS n FROM rides\n```", "There are 3 rides.")
    assert result["answer"] == "There are 3 rides."
    assert result["sql"] == "SELECT count(*) AS n FROM rides"


def test_a_failed_query_is_corrected_from_its_error(run):
    def query(text):
        if "ridez" in text:
            raise psycopg2.ProgrammingError('relation "ridez" does not exist')
        return ["n"], [(3,)]

    result, script = run("SELECT count(*) FROM ridez", "SELECT count(*) FROM rides", "3 rides.", query=query)
    assert result["attempts"] == 2
    assert "ridez\" does not exist" in script.prompts[1]


def test_gives_up_after_three_refused_queries(run):
    from dex.sql_guard import check

    result, script = run(*["DROP TABLE rides"] * 3, query=check)
    assert result["attempts"] == 3 and not script.replies
    assert result["answer"].startswith("I only run queries that read data.")


def test_a_request_to_change_data_is_never_reported_as_done(run):
    result, script = run("READ ONLY")
    assert result["answer"] == "I can only read this database, so nothing was changed."
    assert len(script.prompts) == 1


def test_file_agent_sends_finished_steps_back_as_text(monkeypatch, tmp_path):
    from dex.agents import etl_analyst as etl

    monkeypatch.setattr("dex.etl_tools.DATA_DIR", tmp_path)
    source = tmp_path / "in.csv"
    source.write_text("a\n1\n2\n")
    call = {"name": "transform", "args": {"input_path": str(source), "instruction": "keep a > 1", "name": "out"}, "id": "1"}
    script = Script(AIMessage("", tool_calls=[call]), "def transform(df):\n    return df[df.a > 1]", "Saved it.")
    script.bind_tools = lambda tools: script
    monkeypatch.setattr(etl, "get_llm", lambda job="simple": script)

    result = etl.etl_analyst.invoke({"messages": [("user", "Keep rows where a is over 1")]})
    assert result["messages"][-1].text == "Saved it."
    last_prompt = script.prompts[-1]
    assert [m.type for m in last_prompt] == ["system", "human"]
    assert "Saved 1 rows" in last_prompt[1].text and "def transform" not in last_prompt[1].text
