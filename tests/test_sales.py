"""query_sales (care log): species filter + total, and summary beyond 10 rows."""
from src.tools import notion_reader as nr


def test_product_filter_and_total(monkeypatch):
    rows = [
        {"Date": "2026-02-20", "Species": "Hedgehog", "Quantity": 30},
        {"Date": "2026-02-21", "Species": "Fox", "Quantity": 50},
        {"Date": "2026-02-10", "Species": "Hedgehog", "Quantity": 20},
    ]
    monkeypatch.setattr(nr, "query_database", lambda _db: rows)
    out = nr.query_sales.invoke({"product": "hedgehog"})
    assert "total: 50" in out          # 30 + 20, fox excluded
    assert "Hedgehog" in out and "Fox" not in out

    # Weekly summary: deterministic sum computed by the code (readable labels)
    recap = nr.query_sales.invoke({"product": "hedgehog", "group_by": "week"})
    assert "Feb 09 to Feb 15" in recap and "Feb 16 to Feb 22" in recap   # 10/02 and 20/02
    assert "total: 50" in recap


def test_total_coerces_string_quantities(monkeypatch):
    """Regression: a quantity returned as text by Notion was dropped from the total."""
    rows = [
        {"Date": "2026-02-20", "Species": "Hedgehog", "Quantity": "30"},
        {"Date": "2026-02-21", "Species": "Hedgehog", "Quantity": "12.5"},
    ]
    monkeypatch.setattr(nr, "query_database", lambda _db: rows)
    out = nr.query_sales.invoke({"product": "hedgehog"})
    assert "total: 42.5" in out


def test_auto_weekly_summary_when_many_dated_rows(monkeypatch):
    rows = [{"Date": f"2026-02-{d:02d}", "Species": "Hedgehog", "Quantity": 1} for d in range(1, 16)]
    monkeypatch.setattr(nr, "query_database", lambda _db: rows)
    out = nr.query_sales.invoke({})            # >10 dated rows, no group_by
    assert "weekly summary" in out and "Week" in out
    assert "total: 15" in out                  # total over the 15 rows
    assert "rows total" not in out             # summary table, not raw truncated
