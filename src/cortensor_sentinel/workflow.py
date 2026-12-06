"""Repeatable 5-stage OpenMinion 0.1 SDK workflow for Cortensor Router triage."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openminion import (
    APIRuntime,
    Agent,
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    subagent,
)

from .models import SentinelTriageReport
from .router_state import RouterStateStore
from .tools import build_sentinel_tools


def make_single_shot_approval(allowed_tool: str, allow: bool, audit_events: list[dict[str, Any]]):
    """Consume an operator allowance at most once for the expected write tool."""
    consumed = False

    def _decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        nonlocal consumed
        decision = bool(allow and not consumed and tool_name == allowed_tool)
        if decision:
            consumed = True
        audit_events.append(
            {
                "approval_id": approval_id,
                "tool_name": tool_name,
                "args": args,
                "approved": decision,
            }
        )
        return decision

    return _decide


def run_sentinel_workflow(
    *,
    config_path: Path,
    workspace_dir: Path,
    agent_id: str = "sentinel",
    timeout_seconds: float = 120.0,
) -> dict[str, Any]:
    """Execute the full OpenMinion diagnostic, session-memory, approval, delegation & typed report loop."""
    home_root = workspace_dir / ".om_runtime" / "home"
    data_root = workspace_dir / ".om_runtime" / "data"
    state_file = workspace_dir / ".om_runtime" / "router_cluster_state.json"
    store = RouterStateStore(state_file)
    store.reset()
    tools_map = build_sentinel_tools(store)

    approval_audit: list[dict[str, Any]] = []
    trace_summary: dict[str, Any] = {"stages": {}}

    runtime = APIRuntime.from_config_path(
        str(config_path),
        home_root=str(home_root),
        data_root=str(data_root),
    )
    try:
        # Stage 1: Runtime posture & capability diagnostics
        print("  [1/5] Inspecting APIRuntime posture...", flush=True)
        posture = runtime.runtime_posture(agent_id=agent_id)
        trace_summary["stages"]["1_runtime_posture"] = {
            "runtime_mode": posture.get("runtime_mode"),
            "brain_bridge_active": posture.get("brain_bridge_active"),
        }

        # Stage 2: READ_ONLY tool execution + durable session continuity vs isolation
        print("  [2/5] Running READ_ONLY triage & session continuity checks...", flush=True)
        with Agent(
            runtime=runtime,
            agent_id=agent_id,
            name="triage-inspector",
            instructions=(
                "Call inspect_router_sessions, identify which session_id is stalled on "
                "offchain_urn_stalled and which session_id is the fastest healthy backup. Be concise."
            ),
            tools=[tools_map["inspect_router_sessions"], tools_map["verify_cortensor_health_probes"]],
            forced_tools=["inspect_router_sessions"],
            session_id="cortensor-incident-001",
        ) as inspector:
            triage_turn = inspector.run(
                "Inspect the Cortensor Router sessions and report the stalled session ID and healthy backup ID.",
                timeout_seconds=timeout_seconds,
            )

        with Agent(
            runtime=runtime,
            agent_id=agent_id,
            name="session-verifier",
            instructions="Answer concisely in one short sentence using the conversation history.",
            tools=[],
            session_id="cortensor-incident-001",
        ) as verifier:
            memory_turn = verifier.run(
                "Based on the router inspection above in this session, state in one short sentence which three-digit session ID is stalled.",
                timeout_seconds=timeout_seconds,
            )
            isolated_turn = verifier.run(
                "Do you have any prior incident session ID stored in this fresh session? Reply Yes or No briefly.",
                session_id="cortensor-isolated-check",
                timeout_seconds=timeout_seconds,
            )

        trace_summary["stages"]["2_triage_and_sessions"] = {
            "triage_text": triage_turn.text,
            "shared_session_id": triage_turn.session_id,
            "shared_followup_text": memory_turn.text,
            "isolated_session_id": isolated_turn.session_id,
            "isolated_text": isolated_turn.text,
        }

        # Stage 3: Policy-gated write tool (first denied safely, then approved once)
        with Agent(
            runtime=runtime,
            agent_id=agent_id,
            name="failover-operator",
            instructions="Call quarantine_stalled_session for session_id 101 and summarize the result.",
            tools=[tools_map["quarantine_stalled_session"]],
            forced_tools=["quarantine_stalled_session"],
            session_id="cortensor-remediation-001",
        ) as operator_agent:
            denied_res = operator_agent.run(
                "Quarantine stalled Cortensor session 101.",
                approval_callback=make_single_shot_approval("quarantine_stalled_session", False, approval_audit),
                timeout_seconds=timeout_seconds,
            )
            primary_after_deny = store.load()["active_primary_session"]

            approved_res = operator_agent.run(
                "Quarantine stalled Cortensor session 101 now.",
                session_id="cortensor-remediation-002",
                approval_callback=make_single_shot_approval("quarantine_stalled_session", True, approval_audit),
                timeout_seconds=timeout_seconds,
            )
            updated_cluster = store.load()

        trace_summary["stages"]["3_policy_gated_failover"] = {
            "denied_turn_text": denied_res.text,
            "primary_after_deny": primary_after_deny,
            "approved_turn_text": approved_res.text,
            "primary_after_approve": updated_cluster["active_primary_session"],
            "healthy_pool_after_approve": updated_cluster["failover_session_ids"],
            "approval_audit": approval_audit,
        }

        # Stage 4: Bounded subagent verification
        with Agent(
            runtime=runtime,
            agent_id=agent_id,
            name="lead-coordinator",
            tools=[tools_map["inspect_router_sessions"]],
        ) as coordinator:
            reviewer = subagent(
                coordinator,
                name="post-failover-auditor",
                instructions=(
                    "Call inspect_router_sessions and confirm in one short sentence that stalled session 101 "
                    "is quarantined and healthy session 102 is active."
                ),
                tools=[tools_map["inspect_router_sessions"]],
                timeout_seconds=120,
            )
            subagent_review = reviewer.run(
                "Inspect the router session pool after failover and confirm session 101 is quarantined and session 102 is active."
            )
        trace_summary["stages"]["4_subagent_audit"] = {
            "auditor_text": subagent_review.text,
        }

        # Stage 5: Pydantic-validated structured output report
        blocks_used = [
            "APIRuntime",
            "Agent",
            "@tool(READ_ONLY)",
            "@tool(policy-gated)",
            "approval_callback",
            "sessions",
            "subagent",
            "output_type(Pydantic)",
            "diagnostics",
        ]
        with Agent(
            runtime=runtime,
            agent_id=agent_id,
            name="report-emitter",
            instructions=(
                "Output ONLY raw valid JSON matching SentinelTriageReport with exact keys: "
                "overall_health (must be 'recovered'), primary_session_id (integer), "
                "quarantined_sessions (array of integers), root_cause_summary (string), "
                "recommended_operator_action (string), openminion_blocks_exercised (array of strings)."
            ),
            tools=[],
            output_type=SentinelTriageReport,
            session_id="cortensor-report-001",
        ) as reporter:
            typed_turn = reporter.run(
                "Produce the exact JSON object now for these facts:\n"
                'overall_health="recovered", primary_session_id='
                f"{updated_cluster['active_primary_session']}, quarantined_sessions=[101], "
                'root_cause_summary="Session 101 stalled on EMPTY_URN_CONTENT offchain blob", '
                'recommended_operator_action="Keep traffic on dedicated session 102 and inspect S3 blob worker", '
                f"openminion_blocks_exercised={json.dumps(blocks_used)}.",
                timeout_seconds=timeout_seconds,
            )
        report: SentinelTriageReport = typed_turn.output
        trace_summary["stages"]["5_structured_report"] = report.model_dump()
        return trace_summary

    except (ProviderError, TurnTimeoutError, AgentOutputValidationError) as exc:
        trace_summary["error"] = {"type": type(exc).__name__, "detail": str(exc)}
        raise
    finally:
        runtime.close()
