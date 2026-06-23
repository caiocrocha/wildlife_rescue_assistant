import chainlit as cl
import chainlit.data as cl_data
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command

from src.agent.graph import create_graph, make_title
from src.config import APP_PASSWORD, APP_USER, DATABASE_URL

WELCOME_MESSAGE = (
    "Hello! 🦊 I'm your wildlife rescue center assistant. Here's what I can do:\n\n"
    "**📦 Supplies** — check stock levels and flag what's running low\n"
    "**🦊 Animals** — look up animals currently in care\n"
    "**📊 Care log** — review feeding, treatment, and care history\n"
    "**📧 Orders** — draft and send supplier orders by email\n"
    "**🏦 Donations** — list GoCardless donors and payments\n\n"
    "**Try asking:**\n"
    "- *\"How much puppy milk do I have left?\"*\n"
    "- *\"What needs ordering this week?\"*\n"
    "- *\"Show the animals admitted recently\"*\n"
    "- *\"Email the supplier to restock formula\"*\n\n"
    "What can I help with?"
)

_ICON = "https://cdn.jsdelivr.net/npm/lucide-static@latest/icons/{}.svg"

STARTERS = [
    ("Low stock check", "What supplies are running low and need ordering?", "package-x"),
    ("Stock lookup", "How much puppy milk do I have left?", "milk"),
    ("Animals in care", "Show the animals currently in care.", "paw-print"),
    ("Recent admissions", "Which animals were admitted recently?", "heart-pulse"),
    ("Care log", "Show the recent feeding and treatment history.", "clipboard-list"),
    ("Draft supplier order", "Email the supplier to restock formula.", "mail"),
    ("Donors", "List recent GoCardless donors.", "users"),
    ("Payments", "Show recent donation payments.", "credit-card"),
]


@cl.set_starters
async def set_starters():
    return [
        cl.Starter(label=label, message=message, icon=_ICON.format(icon))
        for label, message, icon in STARTERS
    ]


TOOL_LABELS = {
    "query_stock": "📦 Care supplies lookup",
    "query_products": "🦊 Animals in care lookup",
    "query_sales": "📊 Care log lookup",
    "send_supplier_order": "📧 Supplier order",
    "send_general_email": "✉️ Free-form email",
    "check_stock_alerts": "⚠️ Stock alerts",
    "list_gocardless_customers": "🏦 GoCardless donors",
    "list_gocardless_payments": "🏦 GoCardless payments",
}


# --- Multi-chat persistence (enabled if DATABASE_URL is set) ---------------- #

def _async_conninfo(url: str) -> str:
    url = url.split("?")[0]
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix):]
    return url


if DATABASE_URL:
    from chainlit.data.sql_alchemy import SQLAlchemyDataLayer

    @cl.data_layer
    def get_data_layer():
        return SQLAlchemyDataLayer(conninfo=_async_conninfo(DATABASE_URL), ssl_require=True)

    @cl.password_auth_callback
    def auth_callback(username: str, password: str):
        if username == APP_USER and password == APP_PASSWORD and password:
            return cl.User(identifier=username)
        return None


# --- Lifecycle -------------------------------------------------------------- #

@cl.on_chat_start
async def on_chat_start():
    cl.user_session.set("graph", create_graph())
    cl.user_session.set("thread_id", cl.context.session.id)
    await cl.Message(content=WELCOME_MESSAGE).send()


@cl.on_chat_resume
async def on_chat_resume(thread: dict):
    """Graph state is in the checkpointer — just recreate the graph instance."""
    cl.user_session.set("graph", create_graph())
    cl.user_session.set("thread_id", thread.get("id", cl.context.session.id))


# --- Helpers ---------------------------------------------------------------- #

def _graph_config() -> dict:
    return {"configurable": {"thread_id": cl.user_session.get("thread_id")}}


async def _display_tool_steps(new_messages: list):
    for msg in new_messages:
        if isinstance(msg, AIMessage) and msg.tool_calls:
            for tc in msg.tool_calls:
                async with cl.Step(name=TOOL_LABELS.get(tc["name"], tc["name"]), type="tool") as step:
                    step.input = str(tc["args"])
                    step.output = next(
                        (m.content for m in new_messages
                         if isinstance(m, ToolMessage) and m.tool_call_id == tc["id"]),
                        "",
                    )


def _extract_interrupt(graph) -> dict | None:
    """Check if the graph is paused on an interrupt (email preview awaiting confirmation)."""
    state = graph.get_state(_graph_config())
    if state.next:
        for task in state.tasks:
            if hasattr(task, "interrupts") and task.interrupts:
                return task.interrupts[0].value
    return None


def _final_text(new_messages: list) -> str:
    for msg in reversed(new_messages):
        if isinstance(msg, AIMessage) and msg.content:
            return msg.content
    return ""


def _render_email_preview(pending: dict, explanation: str) -> str:
    """Render the pending email as a readable quoted block (not raw code)."""
    if pending["type"] == "supplier_order":
        header = f"📧 Order to {pending['supplier_name']} — {pending['email']}"
    else:
        header = f"✉️ To {pending['to_email']} — subject: {pending['subject']}"
    quoted = "\n".join(f"> {line}" for line in pending["body"].splitlines())
    parts = [explanation, header, quoted, pending.get("warning")]
    return "\n\n".join(p for p in parts if p)


async def _set_thread_title(first_message: str):
    data_layer = cl_data.get_data_layer()
    if not data_layer:
        return
    title = await cl.make_async(make_title)(first_message)
    await data_layer.update_thread(thread_id=cl.context.session.thread_id, name=title)


# --- Main message ----------------------------------------------------------- #

@cl.on_message
async def on_message(message: cl.Message):
    graph = cl.user_session.get("graph")
    config = _graph_config()
    prev_state = graph.get_state(config)
    prev_count = len(prev_state.values.get("messages", []))
    is_first = prev_count == 0

    result = await cl.make_async(graph.invoke)(
        {"messages": [HumanMessage(content=message.content)]},
        config=config,
    )

    # +1 skips the user message we just sent; invoke returns the full accumulated history
    turn_messages = result.get("messages", [])[prev_count + 1:]
    await _display_tool_steps(turn_messages)

    pending = _extract_interrupt(graph)
    if pending:
        content = _render_email_preview(pending, _final_text(turn_messages))
        actions = [
            cl.Action(name="confirm_email", payload={"action": "confirm"}, label="✅ Yes, send it!"),
            cl.Action(name="cancel_email", payload={"action": "cancel"}, label="❌ No, cancel"),
        ]
        await cl.Message(content=content, actions=actions).send()
    else:
        text = _final_text(turn_messages)
        if text:
            await cl.Message(content=text).send()

    if is_first:
        await _set_thread_title(message.content)


@cl.action_callback("confirm_email")
async def on_confirm_email(action: cl.Action):
    graph = cl.user_session.get("graph")
    config = _graph_config()
    prev_count = len(graph.get_state(config).values.get("messages", []))

    result = await cl.make_async(graph.invoke)(
        Command(resume={"approved": True}),
        config=config,
    )
    turn_messages = result.get("messages", [])[prev_count:]
    text = _final_text(turn_messages)
    if text:
        await cl.Message(content=text).send()
    await action.remove()


@cl.action_callback("cancel_email")
async def on_cancel_email(action: cl.Action):
    graph = cl.user_session.get("graph")
    config = _graph_config()

    await cl.make_async(graph.invoke)(
        Command(resume={"approved": False}),
        config=config,
    )
    await cl.Message(content="Email cancelled, never mind! 🙂").send()
    await action.remove()
