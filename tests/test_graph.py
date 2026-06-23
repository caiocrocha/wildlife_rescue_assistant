"""Graph orchestration tests: scope routing, checkpointer persistence, HITL interrupt."""
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from src.agent.graph import _REFUSAL


@pytest.fixture
def mock_scope():
    """Control scope classifier without LLM calls."""
    with patch("src.agent.graph.in_scope") as mock:
        yield mock


@pytest.fixture
def mock_react_agent():
    """Replace the inner react agent to avoid LLM calls."""
    with patch("src.agent.graph._react_agent") as mock:
        yield mock


def _build_graph():
    from src.agent.graph import create_graph
    return create_graph()


def test_off_topic_goes_to_refuse_node(mock_scope, mock_react_agent):
    """Out-of-scope message → refuse node → refusal message, agent never called."""
    mock_scope.return_value = False

    graph = _build_graph()
    result = graph.invoke(
        {"messages": [HumanMessage(content="Who won the world cup?")]},
        config={"configurable": {"thread_id": "test-scope"}},
    )

    messages = result["messages"]
    assert any(_REFUSAL in m.content for m in messages if isinstance(m, AIMessage))
    mock_react_agent.invoke.assert_not_called()


def test_checkpointer_persists_and_agent_runs(mock_scope, mock_react_agent):
    """In-scope → agent node runs; same thread_id → state accumulates across turns."""
    mock_scope.return_value = True
    mock_react_agent.invoke.side_effect = [
        {"messages": [HumanMessage(content="msg1"), AIMessage(content="reply1")]},
        {"messages": [
            HumanMessage(content="msg1"), AIMessage(content="reply1"),
            HumanMessage(content="msg2"), AIMessage(content="reply2"),
        ]},
    ]

    graph = _build_graph()
    config = {"configurable": {"thread_id": "test-persist"}}

    graph.invoke({"messages": [HumanMessage(content="msg1")]}, config=config)
    assert mock_react_agent.invoke.called  # in-scope → agent node ran
    assert len(graph.get_state(config).values["messages"]) >= 2

    graph.invoke({"messages": [HumanMessage(content="msg2")]}, config=config)
    assert len(graph.get_state(config).values["messages"]) >= 4  # state accumulated
