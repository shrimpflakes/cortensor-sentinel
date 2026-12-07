# Cortensor Hackathon #5 — Ready-to-Submit Package

## 1. DoraHacks `Submit Build` Form Fields
- **Hackathon URL**: https://dorahacks.io/hackathon/2418/detail
- **Build Name**: `Cortensor Sentinel — OpenMinion 0.1 Router Triage & Failover Agent`
- **Elevator Pitch / Tagline**:
  > Inspectable SRE & session-failover agent built on the OpenMinion 0.1 Python SDK for Cortensor Mainnet Full Alpha routers, exercising 9 core SDK building blocks and shipping with 4 verified upstream OpenMinion bug fixes.
- **Tracks / Tags**: `agentic`, `openai`, `sdk`, `Cortensor`, `OpenMinion`, `Python`
- **Public GitHub Repository**: https://github.com/shrimpflakes/cortensor-sentinel
- **Demo Video Link (YouTube)**: https://youtu.be/dQAsycVyH1M
- **Demo Video File**: `demo_Recording/cortensor_sentinel_demo.mp4` (1080p H.264 + narrated audio, 2m13s)

---

## 2. Full Submission Description (Copy-Paste into DoraHacks / Hackathon PR)

### Overview
**Cortensor Sentinel** (`cortensor-sentinel`) is a repeatable, real-model-backed diagnostic and failover agent built with the **OpenMinion `0.1` Python SDK** (`openminion==0.1.25`). It solves a concrete Cortensor Mainnet Full Alpha operator problem: detecting `EMPTY_URN_CONTENT` (`urn:blob` off-chain result stalls) across Cortensor Router session pools, gating state-mutating session quarantine behind human-in-the-loop OpenMinion Action Policy approvals, auditing post-failover state with a bounded subagent, and emitting a Pydantic-validated `SentinelTriageReport`.

### OpenMinion `0.1` SDK Workflow (5 Stages)
1. **Application-Owned `APIRuntime` & Posture Diagnostics**: Shares one `APIRuntime` across five `Agent` contexts with isolated `--home-root` / `--data-root` and inspects `runtime.runtime_posture()`.
2. **Read-Only `@tool` Triage & Durable Sessions**: Runs `@tool(min_scope="READ_ONLY", idempotent=True)` probes (`inspect_router_sessions`, `verify_cortensor_health_probes`) with zero confirmation friction, then verifies SQLite session recall on `cortensor-incident-001` vs. clean isolation on `cortensor-isolated-check`.
3. **Policy-Gated `@tool` Remediation (`approval_callback`)**: Exercises an undecorated mutating `@tool` (`quarantine_stalled_session`) twice—first **denied** by the operator callback (proving zero state mutation), then **approved once** via a single-shot allowance, promoting healthy session `102`.
4. **Bounded Subagent Audit**: Spawns `subagent(coordinator, name="post-failover-auditor", timeout_seconds=60)` to verify the cluster audit log.
5. **Typed Pydantic Output**: Validates the final report via `Agent(output_type=SentinelTriageReport)` with explicit handling for `ProviderError`, `TurnTimeoutError`, and `AgentOutputValidationError`.

### Building Blocks Tested & What We Learned
- **Exercised**: `APIRuntime`, `Agent`, `@tool` (`READ_ONLY` + write policy), `approval_callback`, durable `sessions`, `subagent`, `output_type` (Pydantic), `doctor` / `health` probes, and both `cortensor` (`/api/v2/completions`) and `openai` (`/v1/chat/completions`) model adapters backed by real `Qwen/Qwen2.5-0.5B-Instruct` neural inference.
- **Full evaluation & actionable recommendations**: See [`docs/BUILDING_BLOCKS_TESTED.md`](docs/BUILDING_BLOCKS_TESTED.md).

### Bonus: Original OpenMinion Bugs Reported & Fixed (with `pytest` Regression Suite)
While testing Cortensor Router workflows on `openminion==0.1.25` (Windows 11, Python 3.14.3), we reproduced and patched **4 bugs** (see [`docs/BUG_REPORTS_AND_FIX_PRS.md`](docs/BUG_REPORTS_AND_FIX_PRS.md) and [`patches/0001-fix-cortensor-router-setup-probes-and-tool-turns.patch`](patches/0001-fix-cortensor-router-setup-probes-and-tool-turns.patch)):
1. **`setup_catalog.py`**: `openminion setup --provider cortensor-router --no-chat` rejected authless local `127.0.0.1:8080` Router setups despite `probes.py` and `CortensorProvider` documenting authless local Router support.
2. **`services/health/probes.py`**: `probe_provider_session` bypassed `resolve_cortensor_runtime_config(config)`, causing `openminion doctor` and `/health` to falsely fail when `CORTENSOR_SESSION_ID` or `CORTENSOR_API_MODE` are configured via environment variables.
3. **`providers/cortensor/adapter.py`**: `_complete_via_completion_mode` deleted `tool_call_strategy` (`del tool_call_strategy`) and `_build_completion_prompt` dropped `assistant.tool_calls` with empty `.content` while mislabeling trailing `role="tool"` outputs as `user:`.
4. **`tests/test_health_doctor_probe_parity.py`**: Replaced POSIX-only `/dev/null/...` path assumption so health parity tests pass on Windows (`8 passed`).
