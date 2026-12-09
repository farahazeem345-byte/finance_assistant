"""LLM-based transaction extraction from PDFs/receipts -> validated Transaction objects."""
import json
import os
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional, Protocol, Union

from pydantic import BaseModel, ValidationError, field_validator

from .categorizer import categorize
from .models import Transaction

MAX_BYTES = 10 * 1024 * 1024
CHUNK_CHARS = 6000
TEXT_SUFFIXES = {".txt"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}
SUFFIXES = TEXT_SUFFIXES | IMAGE_SUFFIXES | {".pdf"}

SYSTEM_PROMPT = (
    "Extract financial transactions from the text. Output ONLY JSON: "
    '{"transactions":[{"date":"YYYY-MM-DD","description":str,"amount":positive number,'
    '"type":"income"|"expense"}]}. Include only transactions explicitly present; never invent '
    "any. Receipts: one expense for the total. If none, return {\"transactions\":[]}."
)


class ExtractionError(ValueError):
    pass


class LLMClient(Protocol):
    def complete(self, system: str, user: str) -> str: ...


class HttpLLMClient:
    """OpenAI-compatible chat endpoint (Groq, OpenRouter, Gemini-compat, Ollama, ...)."""

    def __init__(self, api_key: Optional[str] = None, url: Optional[str] = None,
                 model: Optional[str] = None, timeout: int = 60):
        self.api_key = api_key or os.getenv("LLM_API_KEY", "")
        self.url = url or os.getenv("LLM_API_URL", "")
        self.model = model or os.getenv("LLM_MODEL", "")
        self.timeout = timeout
        if not (self.url and self.model):
            raise ExtractionError("Set LLM_API_URL and LLM_MODEL (and LLM_API_KEY if required).")

    def complete(self, system: str, user: str) -> str:
        import requests
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        body = {"model": self.model, "temperature": 0,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        try:
            r = requests.post(self.url, json=body, headers=headers, timeout=self.timeout)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
        except Exception as e:
            raise ExtractionError(f"LLM request failed: {type(e).__name__}") from e  # no key/url leakage


# ---------- text extraction ----------
def extract_text(path: Union[str, Path]) -> str:
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in SUFFIXES:
        raise ExtractionError(f"Unsupported file type: {ext or '(none)'}. Use PDF, PNG, JPG or TXT.")
    if not p.is_file():
        raise ExtractionError(f"File not found: {p.name}")
    if p.stat().st_size > MAX_BYTES:
        raise ExtractionError("File exceeds 10 MB limit.")
    try:
        if ext == ".pdf":
            import pdfplumber
            with pdfplumber.open(p) as pdf:
                text = "\n".join((pg.extract_text() or "") for pg in pdf.pages)
        elif ext in IMAGE_SUFFIXES:
            import pytesseract
            from PIL import Image
            with Image.open(p) as im:
                text = pytesseract.image_to_string(im)
        else:
            text = p.read_text(encoding="utf-8-sig", errors="replace")
    except ExtractionError:
        raise
    except Exception as e:
        hint = " Is Tesseract OCR installed?" if ext in IMAGE_SUFFIXES else ""
        raise ExtractionError(f"Could not read {p.name}: {type(e).__name__}.{hint}") from e
    text = text.strip()
    if not text:
        raise ExtractionError(f"No text found in {p.name} (scanned PDF? try a PNG/JPG with OCR).")
    return text


def chunk_text(text: str, size: int = CHUNK_CHARS) -> list[str]:
    chunks, cur = [], ""
    for line in text.splitlines():
        if cur and len(cur) + len(line) + 1 > size:
            chunks.append(cur)
            cur = ""
        cur += line[:size] + "\n"
    if cur.strip():
        chunks.append(cur)
    return chunks


# ---------- LLM output validation ----------
class RawTx(BaseModel):
    date: str
    description: str
    amount: Decimal
    type: Optional[str] = None

    @field_validator("amount", mode="before")
    @classmethod
    def _amt(cls, v):
        if isinstance(v, str):
            v = re.sub(r"[^\d.\-]", "", v.replace(",", ""))
        try:
            return Decimal(str(v))
        except (InvalidOperation, ValueError):
            raise ValueError("invalid amount")


def parse_llm_json(raw: str) -> list[dict]:
    s = re.sub(r"```(?:json)?", "", raw).strip()
    start = min((i for i in (s.find("{"), s.find("[")) if i != -1), default=-1)
    if start == -1:
        raise ExtractionError("LLM returned no JSON.")
    try:
        data, _ = json.JSONDecoder().raw_decode(s[start:])
    except json.JSONDecodeError as e:
        raise ExtractionError("LLM returned invalid JSON.") from e
    if isinstance(data, dict):
        data = data.get("transactions")
    if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
        raise ExtractionError("LLM JSON missing a 'transactions' list.")
    return data


def _amount_in_text(amount: Decimal, text: str) -> bool:
    """Anti-fabrication: the amount must literally appear in the source text."""
    flat = text.replace(",", "")
    a = abs(amount)
    forms = {f"{a:.2f}", f"{a:.2f}".rstrip("0").rstrip("."), str(a)}
    return any(re.search(rf"(?<![\d.]){re.escape(f)}(?!\d|\.\d)", flat) for f in forms if f)


def validate_rows(rows: list[dict], source_text: str, source: Optional[str] = None
                  ) -> tuple[list[Transaction], list[dict]]:
    txs, errors = [], []
    for i, row in enumerate(rows, 1):
        try:
            r = RawTx.model_validate(row)
            typ = (r.type or "").lower()
            if typ not in {"income", "expense"}:
                typ = "income" if r.amount > 0 and typ in {"credit", "deposit"} else "expense"
            if not _amount_in_text(r.amount, source_text):
                raise ValueError(f"amount {abs(r.amount)} not found in source text")
            from datetime import date as _d
            d = _d.fromisoformat(r.date.strip()[:10])
            txs.append(Transaction(date=d, description=r.description, amount=abs(r.amount), type=typ,
                                   category=categorize(r.description), source=source))
        except (ValidationError, ValueError, TypeError) as e:
            msg = e.errors()[0]["msg"] if isinstance(e, ValidationError) else str(e)
            errors.append({"row": i, "error": msg})
    return txs, errors


def extract_transactions(path: Union[str, Path], client: LLMClient
                         ) -> tuple[list[Transaction], list[dict]]:
    p = Path(path)
    text = extract_text(p)
    all_tx: list[Transaction] = []
    all_err: list[dict] = []
    for chunk in chunk_text(text):
        rows = parse_llm_json(client.complete(SYSTEM_PROMPT, chunk))
        tx, err = validate_rows(rows, chunk, source=p.name)
        all_tx += tx
        all_err += err
    return all_tx, all_err
