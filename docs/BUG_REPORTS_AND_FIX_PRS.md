# OpenMinion 0.1.25 Bug Reports & Substantive Fix Patch

Prepared for **Cortensor Hackathon #5** (*Bonus: Bug Reports and Fix PRs*). All issues below were reproduced on `openminion==0.1.25` (`main` branch checkout, Python `3.14.3`, Windows 11 `win32`) with secrets removed, and verified fixed via `pytest` in [`patches/0001-fix-cortensor-router-setup-probes-and-tool-turns.patch`](../patches/0001-fix-cortensor-router-setup-probes-and-tool-turns.patch).

---

## Bug #1: `openminion setup --provider cortensor-router --no-chat` rejects authless local Router nodes

- **Affected Version & Component**: `openminion==0.1.25`, `src/openminion/modules/llm/setup_catalog.py` (`cortensor-router` preset)
- **Steps to Reproduce**:
  ```bash
  unset CORTENSOR_API_KEY
  openminion setup --provider cortensor-router --model gpt-oss-20b --no-chat
  ```
- **Expected Behavior**: Setup succeeds without `CORTENSOR_API_KEY`, matching `probes.py:151` (*"Cortensor provider has no API key configured; this is valid for local router nodes without auth"*) and `CortensorProvider.complete()` (`required=False`).
- **Actual Behavior**: Setup aborts with `Setup failed: Missing credential for Cortensor Router (direct).` because `ProviderSetupPreset.requires_credential` evaluated to `True`.
- **Substantive Fix**: Added `credential_optional: bool = False` to `ProviderSetupPreset` and enabled `credential_optional=True` on `cortensor-router` (preserving `more_screen_presets()` visibility while allowing authless local Router setup).

---

## Bug #2: `openminion doctor` & `/health` `probe_provider_session` ignore `CORTENSOR_*` environment overrides

- **Affected Version & Component**: `openminion==0.1.25`, `src/openminion/services/health/probes.py` (`probe_provider_session`, `_cortensor_completion_mode`)
- **Steps to Reproduce**:
  1. Set `providers.cortensor.session_id = 0` in `agents.json` (container/CI posture where session IDs are injected via env).
  2. Export `CORTENSOR_SESSION_ID=42` (or `CORTENSOR_API_MODE=openai_chat`) and run `openminion doctor --config agents.json --json`.
- **Expected Behavior**: `provider.cortensor.session_id` reports `status: "ok"` (session `42`), matching live runtime execution via `resolve_cortensor_runtime_config(config)`.
- **Actual Behavior**: `probe_provider_session` reads raw `config.providers.cortensor` without calling `resolve_cortensor_runtime_config(config)`, failing `openminion doctor` with `status: "fail"`. Additionally, `_cortensor_completion_mode` checked `base_url.endswith("/completions")` without `urlparse(base_url).path`, diverging from `CortensorProvider._resolve_api_mode` when query parameters or trailing slashes exist.
- **Substantive Fix**: Updated `probe_provider_session` to resolve `resolve_cortensor_runtime_config(config)` and aligned `_cortensor_completion_mode` URL path parsing with `CortensorProvider`.

---

## Bug #3: `CortensorProvider` drops `tool_call_strategy` and loses multi-turn `assistant.tool_calls` in `cortensor_completion` mode

- **Affected Version & Component**: `openminion==0.1.25`, `src/openminion/modules/llm/providers/cortensor/adapter.py` (`_complete_via_completion_mode`, `_build_completion_prompt`)
- **Steps to Reproduce**:
  1. Configure `providers.cortensor.tool_call_strategy = "native"` and call `_build_completion_payload()` with `tools=[...]`.
  2. Run a 2-turn tool loop where Turn 1 produces `Message(role="assistant", content="", tool_calls=[...])` and Turn 2 appends `Message(role="tool", name="inspect_router_node", content="{...}")`.
- **Expected Behavior**:
  - `tool_call_strategy="native"` suppresses fallback prompt instructions consistently with response parsing.
  - Turn 2 retains the assistant's `tool_calls` invocation and keeps the original `user:` request distinct from the `tool` observation.
- **Actual Behavior**:
  - `_complete_via_completion_mode` executed `del tool_call_strategy` (line 292), causing `_build_completion_prompt` to fall back to `"hybrid"` and inject fallback tool instructions even when response parsing disabled fallback extraction!
  - `_build_completion_prompt` skipped `assistant` messages with empty `.content` (dropping `.tool_calls` completely) and treated the trailing `role="tool"` output as `current_user` (`user: <tool_json>`).
- **Substantive Fix**: Forwarded `tool_call_strategy` into `_build_completion_payload` / `_build_completion_prompt`, serialized `assistant.tool_calls` when `.content` is empty, and formatted trailing tool observations under `Tool execution trace:` while preserving the user question.

---

## Bug #4 (Test Portability): `test_storage_failure_parity` assumes POSIX `/dev/null` on Windows

- **Affected File**: `tests/test_health_doctor_probe_parity.py:31`
- **Issue & Fix**: `storage_path="/dev/null/openminion-health.db"` creates `C:\dev\null\openminion-health.db` on Windows (`status == "ok"`). Replaced with a cross-platform regular-file parent blocker (`blocker_file / "openminion-health.db"`), yielding deterministic failure across Linux, macOS, and Windows.

---

## Verification Evidence

- **Before Fix (`pytest` output)**: [`bug_repro_before_fix.txt`](../bug_repro_before_fix.txt) (`3 failed`)
- **After Fix (`pytest` output)**: [`patches/bug_fix_verification_green.txt`](../patches/bug_fix_verification_green.txt) (`8 passed in 5.53s`)
