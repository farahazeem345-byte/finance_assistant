import json
from datetime import date
from decimal import Decimal as D

import pytest

from app import agent
from app.db import connect, init_db, insert_transactions, set_budget
from app.models import Transaction


class FakeLLM:
    def __init__(self, *outs):
        self.outs, self.prompts = list(outs), []

    def complete(self, system, user):
        self.prompts.append(user)
        return self.outs.pop(0)


@pytest.fixture
def conn():
    c = connect(":memory:")
    init_db(c)
    mk = lambda d, desc, a, t, cat: Transaction(date=d, description=desc, amount=D(a), type=t, category=cat)
    insert_transactions(c, [
        mk(date(2025, 1, 1), "Pay", "3000", "income", "Income"),
        mk(date(2025, 1, 5), "Rent", "1000", "expense", "Rent"),
        mk(date(2025, 1, 9), "Kroger", "200", "expense", "Groceries"),
        mk(date(2025, 2, 9), "Kroger", "300", "expense", "Groceries"),
    ])
    set_budget(c, "Groceries", "2025-01", D("150"))
    return c


def call(tool, **args):
    return json.dumps({"tool": tool, "args": args})


def test_tool_then_answer(conn):
    llm = FakeLLM(call("get_summary", start="2025-01-01", end="2025-01-31"),
                  json.dumps({"answer": "You saved 1800.00."}))
    r = agent.ask(conn, "How much did I save in Jan?", llm)
    assert r.answer == "You saved 1800.00."
    res = json.loads(r.steps[0]["result"])
    assert res["savings"] == "1800.00" and res["savings_rate"] == "60.00"
    assert "Result:" in llm.prompts[1]


def test_budget_and_compare_tools(conn):
    b = json.loads(agent.run_tool(conn, "budget_status", {"month": "2025-01"}))
    assert b[0]["remaining"] == "-50.00" and b[0]["over"] is True
    c = json.loads(agent.run_tool(conn, "compare_periods", dict(
        a_start="2025-01-01", a_end="2025-01-31", b_start="2025-02-01", b_end="2025-02-28")))
    ch = {x["category"]: x["change"] for x in c["categories"]}
    assert ch == {"Rent": "-1000.00", "Groceries": "100.00"}


@pytest.mark.parametrize("name,args,frag", [
    ("nope", {}, "unknown tool"),
    ("budget_status", {"month": "2025-13"}, "YYYY-MM"),
    ("budget_status", {}, "month"),
    ("get_summary", {"start": "yesterday"}, "start"),
    ("compare_periods", {"a_start": "2025-01-01"}, "a_end"),
])
def test_tool_validation_errors(conn, name, args, frag):
    out = json.loads(agent.run_tool(conn, name, args))
    assert frag in out["error"]


def test_bad_replies_recover(conn):
    llm = FakeLLM("sorry, no json", '{"foo":1}', "```json\n" + json.dumps({"answer": "ok"}) + "\n```")
    assert agent.ask(conn, "hi", llm).answer == "ok"
    assert "invalid reply" in llm.prompts[1]


def test_tool_error_is_fed_back(conn):
    llm = FakeLLM(call("budget_status", month="bad"), json.dumps({"answer": "fixed"}))
    r = agent.ask(conn, "q", llm)
    assert "error" in llm.prompts[1] and r.answer == "fixed"


def test_step_cap(conn):
    llm = FakeLLM(*[call("monthly_totals")] * 10)
    r = agent.ask(conn, "loop", llm, max_steps=3)
    assert len(r.steps) == 3 and "step limit" in r.answer


def test_result_truncation(conn, monkeypatch):
    monkeypatch.setattr(agent, "MAX_RESULT_CHARS", 20)
    assert agent.run_tool(conn, "monthly_totals", {}).endswith('"truncated"')


def test_system_prompt_lists_tools():
    for n in agent.TOOLS:
        assert n in agent.SYSTEM_PROMPT
