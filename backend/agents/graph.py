"""LangGraph StateGraph assembly with persistent AsyncSqliteSaver checkpointing."""

from __future__ import annotations

from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from backend.agents.agent1_orchestrator import agent1_orchestrator_node
from backend.agents.agent2a_specialist import agent2a_specialist_node
from backend.agents.agent2b_general import agent2b_general_node
from backend.agents.agent3_coordinator import agent3_coordinator_node
from backend.agents.emergency_gate import emergency_gate_node
from backend.agents.state import HospitalAgentState
from backend.database.session import DatabaseManager
from backend.llm_provider import DualLLMProvider
from backend.mcp_client import MCPClientManager


def _route_after_emergency(state: HospitalAgentState) -> str:
    if state.get("emergency_flag"):
        return END
    return "agent1_orchestrator"


def _route_after_agent1(state: HospitalAgentState) -> str:
    if state.get("emergency_flag"):
        return END
    route = state.get("next_route")
    if route in {"agent2a_specialist", "agent2b_general", "agent3_coordinator"}:
        return route
    return "agent3_coordinator"


def _route_after_agent2b(state: HospitalAgentState) -> str:
    if state.get("next_route") == "agent1_orchestrator":
        return "agent1_orchestrator"
    return "agent3_coordinator"


def build_hospital_graph(
    *,
    llm_provider: DualLLMProvider,
    mcp_client: MCPClientManager,
    db_manager: DatabaseManager,
    checkpointer: Any = None,
):
    """Compile the Hospital Multi-Agent LangGraph state machine."""
    graph = StateGraph(HospitalAgentState)

    async def _node_agent1(state: HospitalAgentState) -> dict[str, Any]:
        return await agent1_orchestrator_node(
            state, llm_provider=llm_provider, mcp_client=mcp_client
        )

    async def _node_agent2a(
        state: HospitalAgentState, config: RunnableConfig
    ) -> dict[str, Any]:
        return await agent2a_specialist_node(
            state, config=config, llm_provider=llm_provider, mcp_client=mcp_client
        )

    async def _node_agent2b(
        state: HospitalAgentState, config: RunnableConfig
    ) -> dict[str, Any]:
        return await agent2b_general_node(
            state, config=config, llm_provider=llm_provider, mcp_client=mcp_client
        )

    async def _node_agent3(
        state: HospitalAgentState, config: RunnableConfig
    ) -> dict[str, Any]:
        return await agent3_coordinator_node(
            state,
            config=config,
            llm_provider=llm_provider,
            db_manager=db_manager,
            mcp_client=mcp_client,
        )

    graph.add_node("emergency_gate", emergency_gate_node)
    graph.add_node("agent1_orchestrator", _node_agent1)
    graph.add_node("agent2a_specialist", _node_agent2a)
    graph.add_node("agent2b_general", _node_agent2b)
    graph.add_node("agent3_coordinator", _node_agent3)

    graph.add_edge(START, "emergency_gate")
    graph.add_conditional_edges(
        "emergency_gate",
        _route_after_emergency,
        {END: END, "agent1_orchestrator": "agent1_orchestrator"},
    )
    graph.add_conditional_edges(
        "agent1_orchestrator",
        _route_after_agent1,
        {
            END: END,
            "agent2a_specialist": "agent2a_specialist",
            "agent2b_general": "agent2b_general",
            "agent3_coordinator": "agent3_coordinator",
        },
    )
    graph.add_edge("agent2a_specialist", "agent3_coordinator")
    graph.add_conditional_edges(
        "agent2b_general",
        _route_after_agent2b,
        {
            "agent1_orchestrator": "agent1_orchestrator",
            "agent3_coordinator": "agent3_coordinator",
        },
    )
    graph.add_edge("agent3_coordinator", END)

    return graph.compile(checkpointer=checkpointer)
