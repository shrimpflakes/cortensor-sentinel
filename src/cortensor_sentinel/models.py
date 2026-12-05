"""Typed Pydantic contracts for OpenMinion structured output validation."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class RouterSessionSnapshot(BaseModel):
    session_id: int
    pool: Literal["dedicated", "ephemeral"]
    model: str
    status: Literal["healthy", "degraded", "offchain_urn_stalled", "quarantined"]
    p95_latency_ms: int
    empty_urn_rate: float = Field(ge=0.0, le=1.0)
    active_miners: int = Field(ge=0)
    last_error: str = ""


class FailoverDecision(BaseModel):
    action_taken: Literal["quarantined_and_rerouted", "denied_by_operator", "none_needed"]
    primary_session_id: int
    backup_session_ids: list[int]
    quarantined_session_ids: list[int]


class SentinelTriageReport(BaseModel):
    """Structured final output validated by OpenMinion Agent(output_type=...)."""

    overall_health: Literal["healthy", "degraded", "recovered", "critical"]
    primary_session_id: int
    quarantined_sessions: list[int]
    root_cause_summary: str
    recommended_operator_action: str
    openminion_blocks_exercised: list[str]
