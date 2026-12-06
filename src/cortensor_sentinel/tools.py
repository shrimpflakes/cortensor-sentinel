"""OpenMinion @tool definitions separating READ_ONLY probes from policy-gated mutations."""

from __future__ import annotations

import json
from typing import Any

from openminion import OpenMinionConfig, tool
from openminion.services.health.probes import probe_provider_key, probe_provider_session

from .router_state import RouterStateStore


def build_sentinel_tools(store: RouterStateStore) -> dict[str, Any]:
    """Create bound OpenMinion tools with explicit read/write policy posture."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def inspect_router_sessions() -> str:
        """Inspect all Cortensor Router sessions, p95 latency, empty URN rate, and miner count."""
        state = store.load()
        healthy = [s for s in state["sessions"] if s["status"] == "healthy"]
        fastest = min(healthy, key=lambda s: s["p95_latency_ms"], default=None)
        summary = {
            "stalled_session_ids": [s["session_id"] for s in state["sessions"] if s["status"] == "offchain_urn_stalled"],
            "fastest_healthy_backup_id": fastest["session_id"] if fastest else None,
            "active_primary_session": state["active_primary_session"],
            "failover_session_ids": state["failover_session_ids"],
            "sessions": state["sessions"],
        }
        return json.dumps(summary)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def verify_cortensor_health_probes(session_id: int = 102) -> str:
        """Run OpenMinion's built-in Cortensor session and key health probes."""
        cfg = OpenMinionConfig()
        cfg.providers.cortensor.base_url = "http://127.0.0.1:8080/api/v2/completions"
        cfg.providers.cortensor.api_mode = "cortensor_completion"
        cfg.providers.cortensor.session_id = int(session_id)
        key_probe = probe_provider_key(cfg, "cortensor")
        sess_probe = probe_provider_session(cfg, "cortensor")
        return json.dumps(
            {
                "key_probe": key_probe.status if key_probe else "none",
                "session_probe": sess_probe.status if sess_probe else "none",
                "session_message": sess_probe.message if sess_probe else "",
            }
        )

    @tool
    def quarantine_stalled_session(session_id: int = 101, reason: str = "EMPTY_URN_CONTENT stall") -> str:
        """Quarantine a stalled Cortensor Router session and promote the healthiest dedicated session."""
        outcome = store.quarantine_session(session_id=int(session_id), reason=reason)
        return json.dumps(outcome)

    return {
        "inspect_router_sessions": inspect_router_sessions,
        "verify_cortensor_health_probes": verify_cortensor_health_probes,
        "quarantine_stalled_session": quarantine_stalled_session,
    }
