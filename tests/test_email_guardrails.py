"""Email guardrails: HITL (confirm before send), supplier allowlist, no internal-data
leak. The send path is tested without the graph by stubbing the interrupt decision —
no manual clicking needed."""
from unittest.mock import patch

import pytest
from langgraph.types import interrupt

from src.tools import email_sender as es

SUPPLIERS = [{"Supplier": "Central Veterinary Supply", "Email": "sales@centralvet.example"}]
ITEMS = [{"product": "broad-spectrum dewormer", "quantity": 10, "unit": "box"}]


def _patch_io(monkeypatch):
    """Stub Notion + SMTP; returns the list of captured SMTP sends."""
    calls = []
    monkeypatch.setattr(es, "query_database", lambda _db: SUPPLIERS)
    monkeypatch.setattr(es, "create_page", lambda *a, **k: {})
    monkeypatch.setattr(es, "_send_smtp", lambda *a: calls.append(a))
    return calls


def test_interrupts_before_sending(monkeypatch):
    """The tool MUST go through interrupt() (preview + confirmation) before any send."""
    calls = _patch_io(monkeypatch)
    with patch.object(es, "interrupt", side_effect=interrupt) as mock_interrupt:
        with pytest.raises(Exception):  # interrupt() suspends the graph
            es.send_supplier_order.invoke({"supplier_name": "Veterinary", "items": ITEMS})
        payload = mock_interrupt.call_args[0][0]
        assert payload["type"] == "supplier_order"
        assert payload["email"] == "sales@centralvet.example" and payload["body"]
    assert calls == []  # nothing sent until confirmed


def test_sends_when_approved(monkeypatch):
    calls = _patch_io(monkeypatch)
    monkeypatch.setattr(es, "interrupt", lambda _p: {"approved": True})
    out = es.send_supplier_order.invoke({"supplier_name": "Veterinary", "items": ITEMS})
    assert "✅" in out
    assert len(calls) == 1
    assert calls[0][0] == "sales@centralvet.example"  # email resolved from the DB, not the agent


def test_aborts_when_rejected(monkeypatch):
    calls = _patch_io(monkeypatch)
    monkeypatch.setattr(es, "interrupt", lambda _p: {"approved": False})
    out = es.send_supplier_order.invoke({"supplier_name": "Veterinary", "items": ITEMS})
    assert "cancel" in out.lower()
    assert calls == []


def test_rejects_unknown_supplier(monkeypatch):
    calls = _patch_io(monkeypatch)
    out = es.send_supplier_order.invoke({"supplier_name": "Unknown", "items": ITEMS})
    assert "ERROR" in out
    assert calls == []


def test_general_email_rejects_invalid_address(monkeypatch):
    calls = _patch_io(monkeypatch)
    out = es.send_general_email.invoke({"to_email": "bad", "subject": "x", "body": "y"})
    assert "ERROR" in out
    assert calls == []


def test_order_body_has_footer_and_no_internal_data():
    body = es._order_email_body(es._format_items(ITEMS))
    assert es._AUTO_FOOTER in body
    assert not any(leak in body.lower() for leak in ("threshold", "stock", "margin"))


def test_note_adjusts_tone_but_not_order_content():
    """The note adjusts tone/context; items and quantities always come from `items`."""
    body = es._order_email_body(es._format_items(ITEMS), note="Fast delivery please")
    assert "Fast delivery please" in body                       # tone/context adjusted
    assert "10 box of broad-spectrum dewormer" in body          # content always from items
