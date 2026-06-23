"""Stock alert tool: care items below their alert threshold."""
from langchain_core.tools import tool

from src.config import NOTION_DB_STOCK_ID
from src.notion_service import query_database, to_number


def _parse_stock_row(row: dict) -> dict:
    """Extract the relevant fields of a care-supplies row by column-name matching."""
    parsed = {
        "name": None, "quantity": None, "threshold": None,
        "unit": None, "supplier": None, "email": None,
    }
    for key, val in row.items():
        kl = key.lower()
        if any(w in kl for w in ("name", "item")):
            parsed["name"] = val
        elif any(w in kl for w in ("quantity", "stock", "qty")):
            parsed["quantity"] = to_number(val)
        elif any(w in kl for w in ("threshold", "alert", "minimum")):
            parsed["threshold"] = to_number(val)
        elif any(w in kl for w in ("email", "mail", "contact")):
            parsed["email"] = val
        elif any(w in kl for w in ("supplier", "vendor")):
            parsed["supplier"] = val
        elif "unit" in kl:
            parsed["unit"] = val
    return parsed


@tool
def check_stock_alerts() -> str:
    """Check stock levels and identify care items below the alert threshold.
    Returns the list of items to order urgently with the supplier information."""
    rows = query_database(NOTION_DB_STOCK_ID)
    if not rows:
        return "Could not read the stock."

    items = [_parse_stock_row(r) for r in rows]
    items = [i for i in items if i["name"] and i["quantity"] is not None and i["threshold"] is not None]
    alerts = [i for i in items if i["quantity"] <= i["threshold"]]

    if not alerts:
        details = [f"{i['name']}: {i['quantity']} {i['unit'] or ''} (threshold: {i['threshold']})" for i in items]
        return "All stock is above the alert thresholds.\n\nDetails:\n" + "\n".join(details)

    # Indicative quantity.
    by_supplier: dict[str, list[str]] = {}
    for a in alerts:
        unit = a["unit"] or ""
        suggested = a["threshold"] * 2 - a["quantity"]
        supplier = a["supplier"] or "Unknown supplier"
        by_supplier.setdefault(supplier, []).append(
            f"  - {a['name']}: {a['quantity']} {unit} (threshold {a['threshold']}) "
            f"→ order ~{suggested:g} {unit} (to reach 2x the threshold)"
        )

    blocks = [f"📦 {supplier}:\n" + "\n".join(lines) for supplier, lines in by_supplier.items()]
    return (
        f"{len(alerts)} item(s) below threshold, by supplier:\n\n"
        + "\n\n".join(blocks)
        + "\n\nIndicative quantities; refine based on recent usage (query_sales), "
        "then prepare a draft per supplier (send_supplier_order)."
    )
