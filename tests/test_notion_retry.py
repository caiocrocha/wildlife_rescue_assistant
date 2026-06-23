"""Notion retry policy (429 / 5xx retryable, the rest not)."""
from src.notion_service import _retryable_status


def test_retryable_status():
    assert _retryable_status(429) and _retryable_status(503)
    assert not _retryable_status(400) and not _retryable_status(None)
