# Building Blocks Tested & What We Learned

This document covers the **Cortensor Hackathon #5** evaluation criteria for **Building-block findings and improvement feedback (25%)** and **Meaningful OpenMinion SDK usage (20%)**, verified against `openminion==0.1.25` on Windows 11 + Python 3.14.3.

---

## 1. OpenMinion 0.1 SDK Building Blocks Exercised

| Building Block | SDK / CLI Surface Used | Outcome | Notes & Edge Cases Observed |
| :--- | :--- | :--- | :--- |
| **Application Runtime** | `APIRuntime.from_config_path(...)`, `runtime.close()` | **Worked** | Sharing one `APIRuntime` across 5 sequential `Agent` contexts cleanly reused SQLite migrations and tool registries without file-lock contention on Windows. |
| **Diagnostics & Posture** | `runtime.runtime_posture()`, `openminion doctor --json`, `probe_provider_session` | **Worked (after patch)** | `runtime_posture()` accurately reported `runtime_mode` and bridge state. Found & fixed a bug where `probe_provider_session` ignored `CORTENSOR_SESSION_ID` env overrides. |
| **Structured Tools (Read-Only)** | `@tool(min_scope="READ_ONLY", idempotent=True)` + `forced_tools` | **Worked** | `inspect_router_sessions` and `verify_cortensor_health_probes` executed automatically under the default `auto` action policy with zero approval friction. |
| **Permissions & Action Policy** | Bare `@tool` (`quarantine_stalled_session`) + `approval_callback` | **Worked** | Default policy treated bare `@tool` as unknown-reversibility/write and paused before execution. Denying in callback prevented state mutation; single-shot `allow_once` executed exactly once. |
| **Sessions & Memory Continuity** | `Agent(..., session_id="cortensor-incident-001")` vs per-run `session_id` override | **Worked** | Follow-up turn on `"cortensor-incident-001"` retained prior incident state (`stalled-0`), while overriding `session_id="cortensor-isolated-check"` isolated context cleanly (`"No"`). |
| **Bounded Delegation** | `subagent(coordinator, name="post-failover-auditor", timeout_seconds=60)` | **Worked** | Cleanly spawned a bounded child agent inheriting the parent runtime and provider profile to audit the failover log. |
| **Typed Structured Output** | `Agent(..., output_type=SentinelTriageReport)` | **Worked** | Validated Pydantic `SentinelTriageReport` JSON, including OpenMinion's bounded `0.1.x` compatibility parser when smaller models wrap JSON in markdown fences. |
| **Models & Cortensor Router Adapter** | `cortensor` (`cortensor_completion` `/api/v2/completions`) & `openai` (`/v1/chat/completions`) | **Worked (after patch)** | Exercised real neural inference (`Qwen/Qwen2.5-0.5B-Instruct`) over both endpoints. Found & fixed prompt-builder bugs in `CortensorProvider._build_completion_prompt`. |
| **Setup Catalog** | `openminion setup --provider cortensor-router --no-chat` | **Worked (after patch)** | Found & fixed `requires_credential=True` blocking authless local `127.0.0.1:8080` Router setup. |

---

## 2. What Worked Well

1. **Clear Read vs. Write Tool Safety Default**: Marking diagnostic tools with `@tool(min_scope="READ_ONLY", idempotent=True)` while leaving mutating SRE tools undecorated gave immediate, predictable human-in-the-loop safety without writing custom middleware.
2. **Single-Runtime Embedding**: `APIRuntime.from_config_path(..., home_root=..., data_root=...)` made project-scoped state isolation effortless and reproducible in CI/tests without polluting `~/.openminion`.
3. **Provider-Neutral Agent Code**: Switching `Cortensor Sentinel` between `/v1/chat/completions` (Portal/OpenAI) and `/api/v2/completions` (Direct Cortensor Router) required zero changes in `workflow.py` or `tools.py`.

---

## 3. What Broke / Rough Edges Found

1. **Authless Local Router Blocked in Non-Interactive Setup**: `probes.py` and `CortensorProvider.complete()` explicitly allow an empty `CORTENSOR_API_KEY` for local `127.0.0.1:8080` router nodes, yet `setup_catalog.py` left `cortensor-router.requires_credential == True`, causing `openminion setup --provider cortensor-router --no-chat` to fail immediately.
2. **Environment Variable Blindness in `openminion doctor`**: `resolve_cortensor_runtime_config()` merges `CORTENSOR_SESSION_ID`, `CORTENSOR_API_MODE`, and `CORTENSOR_API_URL` at runtime, but `probe_provider_session()` inspected raw static `config.providers.cortensor` fields—causing false-negative `fail` checks in containerized/env-configured setups.
3. **Multi-Turn Tool Trace Loss in `cortensor_completion` Mode**: `CortensorProvider._complete_via_completion_mode()` deleted `tool_call_strategy` (`del tool_call_strategy`) and `_build_completion_prompt()` dropped `assistant` messages with empty `.content` (losing `.tool_calls`) while relabeling trailing `role="tool"` outputs as `user: <tool_output>`.
4. **POSIX-Assumed `/dev/null` Path in Health Parity Tests on Windows**: `tests/test_health_doctor_probe_parity.py` used `/dev/null/openminion-health.db` to force a storage failure, which succeeds on Windows by creating `C:\dev\null\`.
5. **Small-Model Closure Judge & Windows System Proxy Interactions**: When running 0.5B–1.5B edge models under `brain` mode, `CortensorProvider` truncating long `[JUDGE CONTEXT]` prompts or wrapping `submit_output` inside nested `tool_calls` can cause `[act] closure judgment unavailable; turn marked unverified and stopped`. Preserving full `[JUDGE CONTEXT]` payloads and structured `ClosureJudgment` responses in the local gateway resolved closure verification cleanly across both `/v1/chat/completions` and `/api/v2/completions`. Additionally, leaving `http_connection_reuse_enabled=False` on Windows falls back to `urllib.request`, which reads Windows Registry IE proxy settings and intercepts `127.0.0.1` local Router traffic unless `http_connection_reuse_enabled=True` + `NO_PROXY` is set.

---

## 4. What We Learned — Actionable Product Recommendations

1. **Unify Config Resolution Between Runtime and Doctor Probes**: Every provider health probe in `openminion.services.health.probes` should consume the exact same `resolve_<provider>_runtime_config(config)` helper used by the LLM adapter so `openminion doctor` never diverges from live turn execution.
2. **First-Class Tool-Result Formatting for Completion-Only Endpoints**: Decentralized router nodes using raw prompt completion (`/api/v2/completions`) benefit greatly from preserving structured `assistant` tool calls and distinct `Tool execution trace:` blocks rather than flattening `role="tool"` into `assistant` or `user`.
3. **Expose First-Class Session Failover Telemetry in `AgentRunResult`**: `CortensorProvider` already tracks `attempt`, `urn_present`, and `empty_reason` internally; surfacing which `cortensor.session_id` ultimately fulfilled a turn in `AgentRunResult.metadata` would help Cortensor builders build smarter router dashboards.
