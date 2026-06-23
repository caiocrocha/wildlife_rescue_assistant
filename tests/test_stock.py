"""Care supplies stock: filter by item, non-truncated table, robust alerts."""
from src.tools import notion_reader as nr
from src.tools import stock_alerts as sa

STOCK_ROWS = [
    {
        "Name": "Puppy milk", "Quantity": 2, "Alert threshold": 5,
        "Unit": "bottle", "Supplier": "Central Veterinary Supply",
        "Supplier email": "sales@centralvet.example",
    },
    {
        "Name": "Broad-spectrum dewormer", "Quantity": 8, "Alert threshold": 4,
        "Unit": "box", "Supplier": "VetPharm Wholesale",
        "Supplier email": "orders@vetpharm.example",
    },
]


def test_query_stock_filters_by_ingredient(monkeypatch):
    monkeypatch.setattr(nr, "query_database", lambda _db: STOCK_ROWS)
    out = nr.query_stock.invoke({"ingredient": "puppy"})
    assert "Puppy milk" in out and "dewormer" not in out and "1 item" in out


def test_query_stock_shows_all_rows(monkeypatch):
    """Regression: the table was capped at 10 rows while the header announced the
    total → the LLM hallucinated the missing rows. Everything must be shown."""
    rows = [{"Name": f"Item {i}", "Quantity": i, "Alert threshold": 5} for i in range(14)]
    monkeypatch.setattr(nr, "query_database", lambda _db: rows)
    out = nr.query_stock.invoke({})
    assert "14 items" in out
    assert all(f"Item {i}" in out for i in range(14))
    assert "shown" not in out  # no truncation


def test_alerts_detects_under_threshold_even_with_string_values(monkeypatch):
    """Regression: numbers returned as text by Notion failed the isinstance check
    → the item was dropped and the alert was missed."""
    rows = [{"Name": "Saline solution", "Quantity": "3", "Alert threshold": "6",
             "Unit": "bottle", "Supplier": "VetPharm Wholesale"}]
    monkeypatch.setattr(sa, "query_database", lambda _db: rows)
    out = sa.check_stock_alerts.invoke({})
    assert "Saline solution" in out and "VetPharm Wholesale" in out
    assert "above" not in out  # correctly detected as an alert


def test_alerts_uses_supplier_name_not_email(monkeypatch):
    """Regression: the 'Supplier email' column matched 'supplier' before 'email'."""
    monkeypatch.setattr(sa, "query_database", lambda _db: [STOCK_ROWS[0]])  # puppy milk 2 < 5
    out = sa.check_stock_alerts.invoke({})
    assert "Central Veterinary Supply" in out
    assert "sales@centralvet.example" not in out.split("📦")[1]  # email absent from the header


def test_alerts_all_ok(monkeypatch):
    monkeypatch.setattr(sa, "query_database", lambda _db: [STOCK_ROWS[1]])  # dewormer 8 > 4
    out = sa.check_stock_alerts.invoke({})
    assert "above the alert thresholds" in out
