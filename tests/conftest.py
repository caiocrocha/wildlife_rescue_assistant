"""Fake environment variables for unit tests.

Set BEFORE any import of `src`, which reads the config at load time.
No real secret required: Notion/SMTP calls are mocked.
"""
import os

_to_test = {
    "OPENROUTER_API_KEY": "test-key",
    "OPENROUTER_MODEL": "test-model",
    "NOTION_API_TOKEN": "test-notion",
    "NOTION_DB_STOCK_ID": "stock",
    "NOTION_DB_PRODUCTS_ID": "products",
    "NOTION_DB_SALES_ID": "sales",
    "NOTION_DB_ORDERS_ID": "orders",
    "MAILTRAP_USER": "user",
    "MAILTRAP_PASS": "pass",
}
if not os.getenv("RUN_INTEGRATION"):
    for _k, _v in _to_test.items():
        os.environ.setdefault(_k, _v)
