"""GoCardless read tools: donors, collected payments, bank transfers.

Uses the official `gocardless_pro` SDK. GoCardless amounts are in the smallest
unit (cents); we convert them to the main unit. Sandbox by default.
"""
import gocardless_pro
from langchain_core.tools import tool

from src.config import GO_CARDLESS_ACCESS_TOKEN

client = gocardless_pro.Client(access_token=GO_CARDLESS_ACCESS_TOKEN, environment="sandbox")


def _money(amount_minor: int, currency: str) -> str:
    return f"{amount_minor / 100:.2f} {currency}"


@tool
def list_gocardless_customers(limit: int = 20) -> str:
    """List GoCardless donors (those who support the center via direct debit)."""
    records = client.customers.list(params={"limit": limit}).records
    if not records:
        return "No GoCardless donors."
    lines = [
        f"- {(c.given_name or '')} {(c.family_name or '')}".strip()
        + (f" ({c.email})" if c.email else "")
        for c in records
    ]
    return f"{len(records)} GoCardless donor(s):\n" + "\n".join(lines)


@tool
def list_gocardless_payments(limit: int = 20) -> str:
    """List payments collected via GoCardless (amount, status, date, label)."""
    records = client.payments.list(params={"limit": limit}).records
    if not records:
        return "No GoCardless payments."
    lines = [
        f"- {_money(p.amount, p.currency)} — {p.description or 'no label'} "
        f"[{p.status}] charged on {p.charge_date}"
        for p in records
    ]
    return f"{len(records)} GoCardless payment(s):\n" + "\n".join(lines)
