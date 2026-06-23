"""Notion read tools: care supplies stock, animals in care, care log."""
import re
from datetime import date, datetime, timedelta

from langchain_core.tools import tool

from src.config import (
    NOTION_DB_PRODUCTS_ID,
    NOTION_DB_SALES_ID,
    NOTION_DB_STOCK_ID,
)
from src.notion_service import query_database, to_number

_TABLE_LIMIT = 10
_DATE_KEYS = ("date", "day")
_PRODUCT_KEYS = ("species", "animal", "name", "product")
_QTY_KEYS = ("quantity", "count", "qty")


def _markdown_table(rows: list[dict], limit: int | None = _TABLE_LIMIT) -> str:
    """Markdown table. If `limit`, show only the first `limit` rows."""
    shown = rows[:limit] if limit else rows
    cols = list(shown[0].keys())
    head = "| " + " | ".join(cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    body = ["| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in shown]
    table = "\n".join([head, sep, *body])
    if limit and len(rows) > limit:
        table += f"\n\n_({len(rows)} rows total, {limit} shown)_"
    return table


def _field(row: dict, keywords: tuple[str, ...]):
    """First value whose column name contains one of the keywords."""
    for key, val in row.items():
        if any(w in key.lower() for w in keywords):
            return val
    return None


def _find_date(row: dict) -> str | None:
    val = _field(row, _DATE_KEYS)
    return val[:10] if isinstance(val, str) and len(val) >= 10 else None


def _product_of(row: dict) -> str:
    """Species name of a care-log row, lowercased (for filtering)."""
    return str(_field(row, _PRODUCT_KEYS) or "").lower()


def _quantity_of(row: dict) -> float | None:
    return to_number(_field(row, _QTY_KEYS))


def _sum_quantity(rows: list[dict]) -> float | None:
    """Sum the quantity/count column. None if absent."""
    qtys = [q for r in rows if (q := _quantity_of(r)) is not None]
    return sum(qtys) if qtys else None


def _group_key(row: dict, by: str) -> tuple[str, str]:
    """(sort key, display label) for grouping."""
    if by in ("week",):
        d = _find_date(row)
        if not d:
            return ("~", "?")
        day = date.fromisoformat(d)
        monday = day - timedelta(days=day.weekday())
        sunday = monday + timedelta(days=6)
        return (monday.isoformat(), f"{monday:%b %d} to {sunday:%b %d}")
    name = str(_field(row, _PRODUCT_KEYS) or "?")
    return (name.lower(), name)


def _aggregate(rows: list[dict], by: str) -> list[tuple[str, float]]:
    """Deterministic sum of quantities, by week (Mon-Sun) or by species."""
    groups: dict[str, list] = {}  # sort key -> [label, total]
    for r in rows:
        qty = _quantity_of(r)
        if qty is None:
            continue
        sort_key, label = _group_key(r, by)
        if sort_key in groups:
            groups[sort_key][1] += qty
        else:
            groups[sort_key] = [label, qty]
    return [(label, total) for _, (label, total) in sorted(groups.items())]


_LAST_WEEK = {"last week", "last_week"}
_THIS_WEEK = {"this week", "this_week"}
_THIS_MONTH = {"this month", "this_month", "current month"}
_LAST_MONTH = {"last month", "last_month", "previous month"}
_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10,
    "november": 11, "december": 12,
}
_DAYS_RE = re.compile(r"^(\d+)\s*(d|day|days)$")
_WEEKS_RE = re.compile(r"^(\d+)\s*(w|week|weeks)$")


def _week_bounds(today: date, weeks_ago: int = 0) -> tuple[str, str]:
    """Mon-Sun bounds of a week. weeks_ago=1 -> last week."""
    monday = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks_ago)
    return monday.isoformat(), (monday + timedelta(days=6)).isoformat()


def _month_range(year: int, month: int) -> tuple[str, str]:
    start = date(year, month, 1)
    end = (date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)) - timedelta(days=1)
    return start.isoformat(), end.isoformat()


def resolve_period(period: str, today: date) -> tuple[str, str] | None:
    """Translate a period into (start, end) ISO dates. None if unknown/ambiguous.

    Handles: last_week, this_week, "7d", "3 weeks", a named month ("february"),
    "this month", "last month". Deterministic: dates are never delegated to the LLM.
    """
    p = period.lower().strip().replace("_", " ")
    if p in _LAST_WEEK:
        return _week_bounds(today, weeks_ago=1)
    if p in _THIS_WEEK:
        monday, _ = _week_bounds(today, weeks_ago=0)
        return monday, today.isoformat()
    if p in _THIS_MONTH:
        return today.replace(day=1).isoformat(), today.isoformat()
    if p in _LAST_MONTH:
        prev_last = today.replace(day=1) - timedelta(days=1)
        return _month_range(prev_last.year, prev_last.month)
    name = p.removeprefix("in ").removeprefix("month of ").strip()
    if name in _MONTHS:
        month = _MONTHS[name]
        year = today.year if month <= today.month else today.year - 1
        return _month_range(year, month)
    if m := _DAYS_RE.match(p):
        days = int(m.group(1))
    elif m := _WEEKS_RE.match(p):
        days = int(m.group(1)) * 7
    else:
        return None
    return (today - timedelta(days=days)).isoformat(), today.isoformat()


@tool
def query_stock(ingredient: str = "") -> str:
    """Read the care supplies stock: medication, food, consumables (quantities, thresholds, suppliers).

    Args:
        ingredient: Filter by item name (e.g. "dewormer", "puppy milk"). Empty = whole stock.
    """
    rows = query_database(NOTION_DB_STOCK_ID)
    if not rows:
        return "No items found in care supplies."
    if ingredient:
        needle = ingredient.lower()
        rows = [r for r in rows if any(
            isinstance(v, str) and needle in v.lower()
            for v in r.values()
        )]
        if not rows:
            return f"No item matching '{ingredient}' in care supplies."
    return (
        f"Care supplies ({len(rows)} item{'s' if len(rows) > 1 else ''}):\n\n"
        + _markdown_table(rows, limit=None)
    )


@tool
def query_products() -> str:
    """Read the list of animals in care (species, status, current care)."""
    rows = query_database(NOTION_DB_PRODUCTS_ID)
    if not rows:
        return "No animals in care found."
    return f"Animals in care ({len(rows)}):\n\n" + _markdown_table(rows, limit=None)


@tool
def query_sales(
    start_date: str = "",
    end_date: str = "",
    period: str = "",
    product: str = "",
    group_by: str = "",
) -> str:
    """Read the care log; totals are computed by the code (the source of truth).

    Args:
        start_date: Start date YYYY-MM-DD (optional)
        end_date: End date YYYY-MM-DD (optional)
        period: Period, e.g. "last_week", "this_week", "7d", "3 weeks",
                a month ("february"), "this month", "last month". Otherwise uses start_date/end_date.
        product: Species name to keep only its entries, e.g. "hedgehog" (optional)
        group_by: "week" or "species" for a per-group quantity summary (optional)
    """
    rows = query_database(NOTION_DB_SALES_ID)
    if not rows:
        return "No entries in the care log."

    today = datetime.now().date()
    bounds = resolve_period(period, today) if period else None
    if bounds is None and start_date:
        bounds = (start_date, end_date or today.isoformat())

    if bounds:
        start, end = bounds
        rows = [r for r in rows if (d := _find_date(r)) and start <= d <= end]
        label = f"{start} to {end}"
    else:
        label = "whole care log"

    if product:
        needle = product.lower()
        rows = [r for r in rows if needle in _product_of(r)]
        label += f" — species: {product}"

    if not rows:
        return f"No care-log entries for the period {label}."

    total = _sum_quantity(rows)
    total_txt = f" — total: {total:g}" if total is not None else ""

    # Automatic weekly summary if many dated rows and no explicit group_by.
    auto = not group_by and len(rows) > _TABLE_LIMIT and any(_find_date(r) for r in rows)
    gb = group_by or ("week" if auto else "")

    if gb:
        col = "Week" if gb in ("week",) else "Species"
        recap = [{col: k, "Quantity": f"{v:g}"} for k, v in _aggregate(rows, gb)]
        note = " — weekly summary" if auto else ""
        return f"Care log ({label}){total_txt}{note}\n\n" + _markdown_table(recap, limit=None)

    return f"Care log ({len(rows)} entries, {label}){total_txt}\n\n" + _markdown_table(rows)
