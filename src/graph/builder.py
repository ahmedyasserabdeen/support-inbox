"""Wire the triage graph.

ingest -> triage -> validate -> policy -> human_review -> finalize -> END
   |         |          |  ^
   |         |          +--+ invalid output, attempts left: back to triage
   |         +-> fallback    model error after the client's own retries
   |                     ^   invalid output, attempts used up
   +---------------------+   empty input
fallback -> policy
"""

from __future__ import annotations

from collections.abc import Callable

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from config.settings import Settings
from src.graph.nodes.fallback import make_fallback_node
from src.graph.nodes.finalize import make_finalize_node
from src.graph.nodes.human_review import make_human_review_node
from src.graph.nodes.ingest import make_ingest_node
from src.graph.nodes.policy import make_policy_node
from src.graph.nodes.triage import make_triage_node
from src.graph.nodes.validate import make_validate_node
from src.graph.state import TriageState
from src.llm.service import LLMService
from src.utils.models import FLAG_EMPTY

INGEST = "ingest"
TRIAGE = "triage"
VALIDATE = "validate"
FALLBACK = "fallback"
POLICY = "policy"
HUMAN_REVIEW = "human_review"
FINALIZE = "finalize"


def route_after_ingest(state: TriageState) -> str:
    """Empty input goes straight to the fallback: there is nothing to send to the model."""
    return FALLBACK if FLAG_EMPTY in (state.get("flags") or []) else TRIAGE


def route_after_triage(state: TriageState) -> str:
    """A transport failure (already retried by the client) goes to the fallback."""
    return FALLBACK if state.get("llm_error") else VALIDATE


def make_route_after_validate(max_attempts: int) -> Callable[[TriageState], str]:
    """Valid output goes to policy; invalid output retries until `max_attempts` calls."""

    def route_after_validate(state: TriageState) -> str:
        if state.get("candidate"):
            return POLICY
        if state.get("attempts", 0) < max_attempts:
            return TRIAGE
        return FALLBACK

    return route_after_validate


def build_graph(
    llm: LLMService, settings: Settings, checkpointer: BaseCheckpointSaver | None = None
) -> CompiledStateGraph:
    """Build and compile the triage graph."""
    graph = StateGraph(TriageState)
    graph.add_node(INGEST, make_ingest_node(settings))
    graph.add_node(TRIAGE, make_triage_node(llm))
    graph.add_node(VALIDATE, make_validate_node())
    graph.add_node(FALLBACK, make_fallback_node())
    graph.add_node(POLICY, make_policy_node(settings))
    graph.add_node(HUMAN_REVIEW, make_human_review_node())
    graph.add_node(FINALIZE, make_finalize_node())

    graph.add_edge(START, INGEST)
    graph.add_conditional_edges(INGEST, route_after_ingest, [TRIAGE, FALLBACK])
    graph.add_conditional_edges(TRIAGE, route_after_triage, [VALIDATE, FALLBACK])
    graph.add_conditional_edges(
        VALIDATE, make_route_after_validate(settings.MAX_LLM_ATTEMPTS), [POLICY, TRIAGE, FALLBACK]
    )
    graph.add_edge(FALLBACK, POLICY)
    graph.add_edge(POLICY, HUMAN_REVIEW)
    graph.add_edge(HUMAN_REVIEW, FINALIZE)
    graph.add_edge(FINALIZE, END)
    return graph.compile(checkpointer=checkpointer)
