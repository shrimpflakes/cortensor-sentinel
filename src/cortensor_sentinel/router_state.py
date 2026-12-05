"""Deterministic + live-HTTP Cortensor Router cluster telemetry store."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import RouterSessionSnapshot

DEFAULT_CLUSTER_SESSIONS: list[dict[str, Any]] = [
    {
        "session_id": 101,
        "pool": "dedicated",
        "model": "gpt-oss-20b",
        "status": "offchain_urn_stalled",
        "p95_latency_ms": 14820,
        "empty_urn_rate": 0.78,
        "active_miners": 1,
        "last_error": "EMPTY_URN_CONTENT: urn:blob:s3://cortensor-alpha/pending-9f3a",
    },
    {
        "session_id": 102,
        "pool": "dedicated",
        "model": "gpt-oss-20b",
        "status": "healthy",
        "p95_latency_ms": 410,
        "empty_urn_rate": 0.01,
        "active_miners": 6,
        "last_error": "",
    },
    {
        "session_id": 205,
        "pool": "ephemeral",
        "model": "oss-20b",
        "status": "healthy",
        "p95_latency_ms": 620,
        "empty_urn_rate": 0.03,
        "active_miners": 5,
        "last_error": "",
    },
]


class RouterStateStore:
    """File-backed state store so OpenMinion tools can inspect and mutate session pools."""

    def __init__(self, state_file: Path) -> None:
        self.state_file = state_file
        if not self.state_file.exists():
            self.reset()

    def reset(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "active_primary_session": 101,
            "failover_session_ids": [101, 102, 205],
            "sessions": DEFAULT_CLUSTER_SESSIONS,
            "audit_log": [],
        }
        self.state_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def load(self) -> dict[str, Any]:
        return json.loads(self.state_file.read_text(encoding="utf-8"))

    def save(self, data: dict[str, Any]) -> None:
        self.state_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def snapshots(self) -> list[RouterSessionSnapshot]:
        raw = self.load()
        return [RouterSessionSnapshot(**item) for item in raw["sessions"]]

    def quarantine_session(self, session_id: int, reason: str) -> dict[str, Any]:
        data = self.load()
        found = False
        for item in data["sessions"]:
            if int(item["session_id"]) == int(session_id):
                item["status"] = "quarantined"
                item["last_error"] = f"Quarantined by Sentinel: {reason}"
                found = True
        if not found:
            return {"ok": False, "error": f"session {session_id} not found"}

        healthy_ids = [
            int(s["session_id"])
            for s in data["sessions"]
            if s["status"] == "healthy"
        ]
        data["failover_session_ids"] = healthy_ids
        if healthy_ids:
            data["active_primary_session"] = healthy_ids[0]
        data["audit_log"].append(
            {
                "event": "quarantine_session",
                "quarantined_session_id": int(session_id),
                "new_primary_session": data["active_primary_session"],
                "healthy_pool": healthy_ids,
                "reason": reason,
            }
        )
        self.save(data)
        return {
            "ok": True,
            "quarantined_session_id": int(session_id),
            "new_primary_session": data["active_primary_session"],
            "healthy_pool": healthy_ids,
        }
