"""Agent graph: scope router → ReAct agent, with MemorySaver checkpointer and HITL via interrupt."""
import warnings

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import create_react_agent
from pydantic import BaseModel, Field

from src.agent.prompts import get_system_prompt
from src.config import GO_CARDLESS_ACCESS_TOKEN, OPENROUTER_API_KEY, OPENROUTER_MODEL
from src.tools.bank_reader import list_gocardless_customers, list_gocardless_payments
from src.tools.email_sender import send_general_email, send_supplier_order
from src.tools.notion_reader import query_products, query_sales, query_stock
from src.tools.stock_alerts import check_stock_alerts

tools = [
    query_stock,
    query_products,
    query_sales,
    send_supplier_order,
    send_general_email,
    check_stock_alerts,
]

if GO_CARDLESS_ACCESS_TOKEN:
    tools += [list_gocardless_customers, list_gocardless_payments]

def _make_llm(temperature: float, max_tokens: int) -> ChatOpenAI:
    return ChatOpenAI(
        model=OPENROUTER_MODEL,
        openai_api_key=OPENROUTER_API_KEY,
        openai_api_base="https://openrouter.ai/api/v1",
        temperature=temperature,
        max_tokens=max_tokens,
    )


llm = _make_llm(temperature=0.3, max_tokens=1024)        # agent + titles
_scope_llm = _make_llm(temperature=0, max_tokens=256)    # domain classifier

_SCOPE_PROMPT = (
    "You filter messages for an assistant that manages a wildlife rescue center "
    "AND its finances.\n"
    "ON TOPIC: care supplies (medication, food, consumables), the care log, "
    "animals in care, species, orders, suppliers, and anything about the center's "
    "money — GoCardless account and donors, payments, donations, transfers, statements. "
    "Also include follow-ups and pleasantries.\n"
    "NEVER refuse small talk or thanks: greetings, pleasantries and conversation openers "
    "are ON TOPIC (e.g. 'hello', 'hi', 'hi there', 'hey', 'good evening', "
    "'how are you?', 'thanks', 'goodbye').\n"
    "OFF TOPIC only if a clear unrelated change of subject (programming, sport, "
    "news, jokes). When in doubt: ON TOPIC.\n"
    "E.g. ON TOPIC: 'my most loyal donors on my bank account', "
    "'my GoCardless payments'. OFF TOPIC: 'reverse a linked list', "
    "'who won the world cup?'."
)

_REFUSAL = (
    "I only handle the wildlife rescue center 🦊 "
    "(care supplies, care log, orders, suppliers). Ask me something about that!"
)


class ScopeDecision(BaseModel):
    on_topic: bool = Field(description="True if the last message relates to the rescue-center assistant")


_scope_classifier = _scope_llm.with_structured_output(ScopeDecision)


def in_scope(messages: list[BaseMessage]) -> bool:
    """Fail-open scope check on recent messages."""
    recent = [m for m in messages if isinstance(m, (HumanMessage, AIMessage)) and m.content][-6:]
    convo = "\n".join(
        f"{'Staff' if isinstance(m, HumanMessage) else 'Assistant'}: {m.content}"
        for m in recent
    )
    try:
        decision = _scope_classifier.invoke(
            [SystemMessage(content=_SCOPE_PROMPT), HumanMessage(content=convo)]
        )
        return decision.on_topic
    except Exception:
        return True


with warnings.catch_warnings():
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    _react_agent = create_react_agent(
        model=llm,
        tools=tools,
        prompt=get_system_prompt(),
    )


def _scope_check(state: MessagesState) -> str:
    return "agent" if in_scope(state["messages"]) else "refuse"


def _refuse(state: MessagesState) -> dict:
    return {"messages": [AIMessage(content=_REFUSAL)]}


def _agent(state: MessagesState) -> dict:
    result = _react_agent.invoke(state)
    return {"messages": result["messages"][len(state["messages"]):]}


_checkpointer = MemorySaver()


def create_graph():
    """Build the orchestration graph. Shared checkpointer preserves state across calls."""
    graph = StateGraph(MessagesState)
    graph.add_node("agent", _agent)
    graph.add_node("refuse", _refuse)
    graph.add_conditional_edges(START, _scope_check, {"agent": "agent", "refuse": "refuse"})
    graph.add_edge("agent", END)
    graph.add_edge("refuse", END)
    return graph.compile(checkpointer=_checkpointer)


def make_title(text: str) -> str:
    """Short title (≤ 6 words) for a conversation thread."""
    prompt = "Give a short title (max 6 words), no quotes, summarizing:\n" + text
    return llm.invoke([HumanMessage(content=prompt)]).content.strip().strip('"')[:60]
