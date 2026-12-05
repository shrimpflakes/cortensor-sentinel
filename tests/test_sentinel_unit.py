"""Unit tests for Cortensor Sentinel state store, OpenMinion tools, and approval callbacks."""

from __future__ import annotations

import json
from pathlib import Path

from cortensor_sentinel.models import SentinelTriageReport
from cortensor_sentinel.router_state import RouterStateStore
from cortensor_sentinel.tools import build_sentinel_tools
from cortensor_sentinel.workflow import make_single_shot_approval


def test_router_state_quarantine_promotes_healthy_session(tmp_path: Path) -> None:
    store = RouterStateStore(tmp_path / "cluster.json")
    initial = store.load()
    assert initial["active_primary_session"] == 101

    res = store.quarantine_session(101, "EMPTY_URN_CONTENT stall")
    assert res["ok"] is True
    assert res["new_primary_session"] == 102
    assert res["healthy_pool"] == [102, 205]


def test_single_shot_approval_enforces_one_time_budget() -> None:
    audit: list[dict] = []
    cb = make_single_shot_approval("quarantine_stalled_session", True, audit)

    assert cb("unexpected_tool", {}, "ap-1") is False
    assert cb("quarantine_stalled_session", {"session_id": 101}, "ap-2") is True
    assert cb("quarantine_stalled_session", {"session_id": 102}, "ap-3") is False
    assert len(audit) == 3


def test_sentinel_tools_and_pydantic_contract(tmp_path: Path) -> None:
    store = RouterStateStore(tmp_path / "cluster.json")
    tools = build_sentinel_tools(store)
    raw = json.loads(tools["inspect_router_sessions"]())
    assert len(raw["sessions"]) == 3

    probe = json.loads(tools["verify_cortensor_health_probes"](102))
    assert probe["session_probe"] == "ok"

    report = SentinelTriageReport(
        overall_health="recovered",
        primary_session_id=102,
        quarantined_sessions=[101],
        root_cause_summary="Session 101 stalled on offchain URN blob",
        recommended_operator_action="Monitor session 102 p95 latency",
        openminion_blocks_exercised=["APIRuntime", "Agent", "@tool"],
    )
    assert report.primary_session_id == 102
