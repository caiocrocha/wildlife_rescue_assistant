"""Integration tests (real APIs), disabled by default.

Enable with real keys in .env:  RUN_INTEGRATION=1 pytest -q
"""
import os

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.getenv("RUN_INTEGRATION"),
        reason="Integration disabled (set RUN_INTEGRATION=1 + real .env keys)",
    ),
]


def test_notion_read_live():
    from src.config import NOTION_DB_STOCK_ID
    from src.notion_service import query_database

    rows = query_database(NOTION_DB_STOCK_ID)
    assert isinstance(rows, list) and rows


def test_gocardless_read_live():
    from src.config import GO_CARDLESS_ACCESS_TOKEN

    if not GO_CARDLESS_ACCESS_TOKEN:
        pytest.skip("GoCardless not configured")
    from src.tools.bank_reader import list_gocardless_customers

    out = list_gocardless_customers.invoke({})
    assert "donor" in out.lower()
