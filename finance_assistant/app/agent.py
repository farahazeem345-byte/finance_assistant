"""Tool-calling finance agent. The LLM only picks tools and phrases answers; Python computes."""
import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from typing import Callable, Optional

from pydantic import BaseModel, ValidationError, field_validator

from . import analytics as an
from .db import fetch_transactions, get_budgets
from .recommendations import recommendations
from .extraction import LLMClient

MAX_STEPS = 5
MAX_RESULT_CHARS = 4000
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _iso(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    date.fromisoformat(v)
    return v


class Range(BaseModel):
    start: Optional[str] = None
    end: Optional[str] = None
    _v = field_validator("start", "end")(_iso)


class MonthArgs(BaseModel):
    month: str

    @field_validator("month")
    @classmethod
    def _m(cls, v):
        if not _MONTH.match(v):
            raise ValueError("month must be YYYY-MM")
        return v


class OptMonth(BaseModel):
    month: Optional[str] = None

    @field_validator("month")
    @classmethod
    def _m(cls, v):
        if v is not None and not _MONTH.match(v):
            raise ValueError("month must be YYYY-MM")
        return v


class CompareArgs(BaseModel):
    a_start: str
    a_end: str
    b_start: str
    b_end: str
    _v = field_validator("a_start", "a_end", "b_start", "b_end")(_iso)


@dataclass
class Tool:
    name: str
    desc: str
    args: type[BaseModel]
    fn: Callable[[sqlite3.Connection, BaseModel], object]


def _txs(conn, a: Range):
    return fetch_transactions(conn, a.start, a.end)


def _recs(conn, month):
    txs = fetch_transactions(conn)
    month = month or (max(t.date.strftime("%Y-%m") for t in txs) if txs else None)
    return recommendations(txs, get_budgets(conn, month) if month else None, month)


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("get_summary", "income, expenses, savings, savings_rate for a date range",
         Range, lambda c, a: an.summary(_txs(c, a))),
    Tool("spending_by_category", "expense totals per category for a date range",
         Range, lambda c, a: an.spending_by_category(_txs(c, a))),
    Tool("monthly_totals", "income/expenses/savings per month",
         Range, lambda c, a: an.monthly_totals(_txs(c, a))),
    Tool("budget_status", "budget limit, spent, remaining per category for a month",
         MonthArgs, lambda c, a: an.budget_status(fetch_transactions(c), get_budgets(c, a.month), a.month)),
    Tool("compare_periods", "compare period B against period A (expenses, income, savings, categories)",
         CompareArgs, lambda c, a: an.compare_periods(
             fetch_transactions(c, a.a_start, a.a_end), fetch_transactions(c, a.b_start, a.b_end))),
    Tool("savings_recommendations", "saving findings for a month (default latest): over-budget, rising, top categories",
         OptMonth, lambda c, a: _recs(c, a.month)),
    Tool("unusual_transactions", "unusually large expenses for a date range",
         Range, lambda c, a: [{"date": t.date, "description": t.description, "amount": t.amount,
                               "category": t.category} for t in an.unusual_transactions(_txs(c, a))]),
]}


def _tool_help() -> str:
    lines = []
    for t in TOOLS.values():
        fields = ", ".join(f"{k}{'?' if not f.is_required() else ''}" for k, f in t.args.model_fields.items())
        lines.append(f"- {t.name}({fields}): {t.desc}")
    return "\n".join(lines)


SYSTEM_PROMPT = (
    "You are a personal finance assistant. Use tools to get data; never compute or guess numbers yourself, "
    "and quote figures only from tool results. Dates: YYYY-MM-DD, months: YYYY-MM.\n"
    "Reply with ONLY one JSON object per turn: "
    '{"tool":"<name>","args":{...}} to call a tool, or {"answer":"<text>"} when done. '
    "For saving advice, base suggestions on the tool data and keep them concise.\n"
    f"Tools:\n{_tool_help()}"
)


def run_tool(conn: sqlite3.Connection, name: str, args: dict) -> str:
    tool = TOOLS.get(name)
    if not tool:
        return json.dumps({"error": f"unknown tool '{name}'"})
    try:
        parsed = tool.args.model_validate(args or {})
        out = json.dumps(tool.fn(conn, parsed), default=str)
    except ValidationError as e:
        return json.dumps({"error": "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())})
    except Exception as e:
        return json.dumps({"error": f"tool failed: {type(e).__name__}"})
    if len(out) > MAX_RESULT_CHARS:
        out = out[:MAX_RESULT_CHARS] + '..."truncated"'
    return out


@dataclass
class AgentResult:
    answer: str
    steps: list[dict] = field(default_factory=list)  # [{tool,args,result}]


def ask(conn: sqlite3.Connection, question: str, client: LLMClient, max_steps: int = MAX_STEPS) -> AgentResult:
    transcript = f"Question: {question.strip()[:1000]}"
    steps: list[dict] = []
    for _ in range(max_steps):
        raw = client.complete(SYSTEM_PROMPT, transcript)
        msg = _decode(raw)
        if msg is None:
            transcript += "\nSystem: invalid reply. Respond with one JSON object only."
            continue
        if "answer" in msg:
            return AgentResult(str(msg["answer"]), steps)
        name, args = msg.get("tool"), msg.get("args") or {}
        if not isinstance(args, dict):
            args = {}
        result = run_tool(conn, str(name), args)
        steps.append({"tool": name, "args": args, "result": result})
        transcript += f"\nCall: {json.dumps({'tool': name, 'args': args})}\nResult: {result}"
    return AgentResult("I couldn't complete that request within the step limit. Try a more specific question.", steps)


def _decode(raw: str) -> Optional[dict]:
    s = re.sub(r"```(?:json)?", "", raw)
    i = s.find("{")
    if i == -1:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(s[i:])
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) and ("answer" in obj or "tool" in obj) else None
