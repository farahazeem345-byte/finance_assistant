import json
from datetime import date
from decimal import Decimal as D

import pytest

from app import extraction as ex
from app.extraction import ExtractionError, extract_transactions, parse_llm_json, validate_rows


class FakeLLM:
    def __init__(self, *outs):
        self.outs, self.calls = list(outs), []

    def complete(self, system, user):
        self.calls.append(user)
        return self.outs.pop(0)


def test_parse_json_variants():
    good = '{"transactions":[{"a":1}]}'
    assert parse_llm_json(good) == [{"a": 1}]
    assert parse_llm_json(f"Here:\n```json\n{good}\n```\nDone") == [{"a": 1}]
    assert parse_llm_json('[{"a":1}]') == [{"a": 1}]
    for bad in ["no json", '{"transactions":', '{"x":1}', "[1,2]"]:
        with pytest.raises(ExtractionError):
            parse_llm_json(bad)


def test_validate_rows():
    text = "01/02 Walmart 52.10\n01/03 Payroll 2,500.00\nTotal 9.5"
    rows = [
        {"date": "2025-01-02", "description": "Walmart", "amount": "$52.10", "type": "expense"},
        {"date": "2025-01-03", "description": "Payroll", "amount": 2500, "type": "income"},
        {"date": "2025-01-04", "description": "Invented", "amount": 77.77, "type": "expense"},
        {"date": "bad", "description": "X", "amount": 9.5},
        {"date": "2025-01-05", "description": "Y", "amount": "abc"},
        {"date": "2025-01-06", "description": "Z", "amount": -9.5},
    ]
    txs, errs = validate_rows(rows, text, "f.pdf")
    assert [(t.description, t.amount, t.type, t.category) for t in txs] == [
        ("Walmart", D("52.10"), "expense", "Groceries"),
        ("Payroll", D("2500.00"), "income", "Income"),
        ("Z", D("9.50"), "expense", "Uncategorized")]
    assert [e["row"] for e in errs] == [3, 4, 5]
    assert "not found" in errs[0]["error"]
    assert txs[0].date == date(2025, 1, 2) and txs[0].source == "f.pdf"


def test_amount_match_is_exact_token():
    assert not ex._amount_in_text(D("5.00"), "total 15.00 and 5.001")
    assert ex._amount_in_text(D("5"), "paid 5.00 today")
    assert ex._amount_in_text(D("1234.5"), "1,234.50")


def test_extract_txt_with_mock(tmp_path):
    p = tmp_path / "r.txt"
    p.write_text("2025-03-01 Starbucks 4.75\n")
    out = json.dumps({"transactions": [{"date": "2025-03-01", "description": "Starbucks",
                                        "amount": 4.75, "type": "expense"}]})
    llm = FakeLLM(out)
    txs, errs = extract_transactions(p, llm)
    assert len(txs) == 1 and not errs and txs[0].category == "Dining" and len(llm.calls) == 1


def test_chunking_and_bad_llm_output(tmp_path):
    p = tmp_path / "big.txt"
    p.write_text("\n".join(f"line {i} " + "x" * 50 for i in range(300)))
    chunks = ex.chunk_text(p.read_text(), size=2000)
    assert len(chunks) > 1 and all(len(c) <= 2100 for c in chunks)
    with pytest.raises(ExtractionError):
        extract_transactions(p, FakeLLM(*["garbage"] * 50))


def test_extract_file_errors(tmp_path):
    with pytest.raises(ExtractionError, match="Unsupported"):
        ex.extract_text(tmp_path / "a.docx")
    with pytest.raises(ExtractionError, match="not found"):
        ex.extract_text(tmp_path / "a.pdf")
    e = tmp_path / "e.txt"
    e.write_text("  ")
    with pytest.raises(ExtractionError, match="No text"):
        ex.extract_text(e)
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    with pytest.raises(ExtractionError, match="Could not read"):
        ex.extract_text(bad)


def test_pdf_text(tmp_path):
    reportlab = pytest.importorskip("reportlab.pdfgen.canvas")
    p = tmp_path / "s.pdf"
    c = reportlab.Canvas(str(p))
    c.drawString(72, 750, "2025-01-02 Walmart 52.10")
    c.save()
    assert "Walmart 52.10" in ex.extract_text(p)


def test_http_client_config(monkeypatch):
    for k in ("LLM_API_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(ExtractionError, match="LLM_API_URL"):
        ex.HttpLLMClient()
