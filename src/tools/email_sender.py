"""Supplier and free-form emails. HITL: each tool calls `interrupt()` to submit a
preview; the actual send only happens after `Command(resume={"approved": True})`."""
import smtplib
import time
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from langchain_core.tools import tool
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from src.config import (
    MAILTRAP_HOST,
    MAILTRAP_PASS,
    MAILTRAP_PORT,
    MAILTRAP_USER,
    NOTION_DB_ORDERS_ID,
    NOTION_DB_STOCK_ID,
    SMTP_FROM_EMAIL,
)
from src.notion_service import create_page, query_database

_AUTO_FOOTER = "This message was sent automatically by the Wildlife Rescue Center management assistant."
_MIN_EMAIL_INTERVAL = 3.0  # seconds between two sends (free Mailtrap limit)
_DUPLICATE_WINDOW_DAYS = 2
_STOPWORDS = {"for", "with", "the", "and", "please", "our", "your", "from", "this"}
_last_sent = 0.0


class OrderItem(BaseModel):
    """Order line: structured fields, no internal data."""
    product: str = Field(description="Item, e.g. 'broad-spectrum dewormer'")
    quantity: float = Field(description="Quantity, e.g. 10")
    unit: str = Field(description="Unit, e.g. 'box', 'bottle', 'kg'")


def _find_supplier_email(supplier_name: str) -> str:
    """Supplier email from the stock database. "" if not found.

    The only way to set an order's email: it always comes from the database,
    never from the agent — so the allowlist is guaranteed by construction.
    """
    needle = supplier_name.lower()
    for row in query_database(NOTION_DB_STOCK_ID):
        if any(isinstance(v, str) and needle in v.lower() for v in row.values()):
            return next((v for v in row.values() if isinstance(v, str) and "@" in v), "")
    return ""


def _significant_words(text: str) -> set[str]:
    return {w for w in text.lower().split() if len(w) > 3 and w not in _STOPWORDS}


def _duplicate_warning(supplier_name: str, items_text: str) -> str | None:
    """Warn if a similar order was placed recently with this supplier."""
    try:
        rows = query_database(NOTION_DB_ORDERS_ID)
    except Exception:
        return None

    cutoff = (datetime.now() - timedelta(days=_DUPLICATE_WINDOW_DAYS)).strftime("%Y-%m-%d")
    needle = supplier_name.lower()
    words = _significant_words(items_text)

    for row in rows:
        date = supplier = products = None
        for key, val in row.items():
            kl = key.lower()
            if "date" in kl and isinstance(val, str):
                date = val[:10]
            elif "supplier" in kl and isinstance(val, str):
                supplier = val.lower()
            elif "item" in kl and isinstance(val, str):
                products = val.lower()
        if date and date >= cutoff and supplier and needle in supplier and products:
            if words & _significant_words(products):
                return (
                    f"⚠️ POSSIBLE DUPLICATE: a similar order with {supplier_name} "
                    f"was placed in the last {_DUPLICATE_WINDOW_DAYS} days."
                )
    return None


def _format_items(items: list) -> str:
    lines = []
    for it in items:
        it = OrderItem(**it) if isinstance(it, dict) else it
        lines.append(f"- {it.quantity:g} {it.unit} of {it.product}")
    return "\n".join(lines)


def _order_email_body(items_text: str, note: str = "") -> str:
    note_block = f"{note.strip()}\n\n" if note.strip() else ""
    return (
        "Hello,\n\n"
        "We would like to place the following order:\n\n"
        f"{items_text}\n\n"
        f"{note_block}"
        "Please confirm availability and the delivery lead time.\n\n"
        "Best regards,\n"
        "Wildlife Rescue Center\n"
        "Supplies & Care team\n\n"
        f"{_AUTO_FOOTER}"
    )


def _general_email_body(body: str) -> str:
    return (
        f"{body}\n\n"
        "Wildlife Rescue Center\n"
        "Supplies & Care team\n\n"
        f"{_AUTO_FOOTER}"
    )


def _send_smtp(to_email: str, subject: str, body: str) -> None:
    global _last_sent
    wait = _MIN_EMAIL_INTERVAL - (time.time() - _last_sent)
    if wait > 0:
        time.sleep(wait)

    msg = MIMEMultipart()
    msg["From"] = SMTP_FROM_EMAIL
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    with smtplib.SMTP(MAILTRAP_HOST, MAILTRAP_PORT) as server:
        server.starttls()
        server.login(MAILTRAP_USER, MAILTRAP_PASS)
        server.sendmail(SMTP_FROM_EMAIL, to_email, msg.as_string())

    _last_sent = time.time()


def _record_order(supplier_name: str, items_text: str, supplier_email: str) -> str:
    now = datetime.now().strftime("%Y-%m-%d")
    ref = f"ORD-{datetime.now().strftime('%Y-%m%d-%H%M')}"
    create_page(
        NOTION_DB_ORDERS_ID,
        {
            "Order reference": {"title": [{"text": {"content": ref}}]},
            "Order date": {"date": {"start": now}},
            "Supplier": {"select": {"name": supplier_name}},
            "Items ordered": {"rich_text": [{"text": {"content": items_text}}]},
            "Sent to email": {"email": supplier_email},
            "Status": {"select": {"name": "Sent"}},
            "Notes": {"rich_text": [{"text": {"content": f"Order sent on {now}"}}]},
        },
    )
    return ref


# --- Tools: interrupt for confirmation, then send ---------------------- #
# The interrupt payload carries only data (recipient, body, warning).
# Rendering the preview is the UI's responsibility.

@tool
def send_supplier_order(supplier_name: str, items: list[OrderItem], note: str = "") -> str:
    """Prepare and send a supplier order after the staff confirms.

    Call this tool as soon as the staff want to order: the supplier email is
    resolved from the database, never ask for it. Describe `items` as structured
    fields (item, quantity, unit) — never internal data.

    Args:
        supplier_name: Supplier name (e.g. "Central Veterinary Supply")
        items: Lines, e.g. [{"product": "broad-spectrum dewormer", "quantity": 10, "unit": "box"}]
        note: Free-form line the staff want to add (tone, desired lead time, detail),
            e.g. "Fast delivery if possible". Used ONLY for tone/context;
            items and quantities always come from `items`, never the note.
    """
    email = _find_supplier_email(supplier_name)
    if not email:
        return f"ERROR: Supplier '{supplier_name}' not found in the database. Check the name."

    items_text = _format_items(items)
    body = _order_email_body(items_text, note)
    decision = interrupt({
        "type": "supplier_order", "supplier_name": supplier_name, "email": email,
        "body": body, "warning": _duplicate_warning(supplier_name, items_text),
    })
    if not decision.get("approved"):
        return "Email cancelled by the staff."

    subject = f"Order - Wildlife Rescue Center - {datetime.now():%d/%m/%Y}"
    try:
        _send_smtp(email, subject, body)
    except Exception as e:
        return f"ERROR: Send failed — {e}. Email NOT sent."
    try:
        ref = _record_order(supplier_name, items_text, email)
    except Exception as e:
        return f"Email sent to {email}, but Notion ERROR: {e}. Order not recorded."
    return f"✅ Order sent to {email} (ref {ref}), recorded in the log."


@tool
def send_general_email(to_email: str, subject: str, body: str) -> str:
    """Prepare and send a free-form email (other than a supplier order) after confirmation.

    Args:
        to_email: Recipient address
        subject: Subject
        body: Message content
    """
    if not to_email or "@" not in to_email:
        return f"ERROR: Invalid email address: '{to_email}'. Email NOT sent."

    full_body = _general_email_body(body)
    decision = interrupt({
        "type": "general_email", "to_email": to_email, "subject": subject, "body": full_body,
    })
    if not decision.get("approved"):
        return "Email cancelled by the staff."

    try:
        _send_smtp(to_email, subject, full_body)
    except Exception as e:
        return f"ERROR: Send failed — {e}. Email NOT sent."
    return f"✅ Email sent to {to_email}."
