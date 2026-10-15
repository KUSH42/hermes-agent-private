# TUI Wire 13b — /gquota Overlay Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** WIRE-GQ-OVERLAY-CLASS, WIRE-GQ-WORKER-FETCH, WIRE-GQ-SLASH, WIRE-GQ-AUTH-ERROR, WIRE-GQ-API-ERROR, WIRE-GQ-EMPTY-TIER, WIRE-GQ-PROGRESS-BAR
**Test file:** `tests/tui/test_gquota_overlay.py`
**Estimated tests:** 19

---

## Summary

Wire `/gquota` in the TUI to a new `GQuotaOverlay` that mirrors the
`SessionOverlay` pattern at `hermes_cli/tui/overlays/_legacy.py:86`. The
overlay fetches Google Code Assist quota buckets via a worker thread
(blocking HTTP + possible OAuth refresh) and renders one progress bar per
bucket, mirroring the CLI behaviour at `cli.py:9296-9309`. Currently the
command is registered as `cli_only=True` in `hermes_cli/commands.py:149`
and has no TUI dispatch.

---

## WIRE-GQ-OVERLAY-CLASS — New `GQuotaOverlay` widget

### Problem

No TUI surface for Gemini Code Assist quota; only `cli.py:9265
_handle_gquota_command` renders it (non-TUI path).

### Fix

New module `hermes_cli/tui/overlays/gquota.py` exporting
`GQuotaOverlay(ModalOverlayMixin, Widget)`. Same lifecycle stanza as
`SessionOverlay` (`_legacy.py:151-156`): permanent widget, bypass
`ModalOverlayMixin.on_mount`, still walk past it. Public API:
`open_overlay()` (show + kick off worker), `_render_buckets(buckets, project_id)`,
`_render_error(kind, exc)`. Mounted from `app.py` compose hook next to the
existing `SessionOverlay(id="session-overlay")` at `app.py:914` as
`GQuotaOverlay(id="gquota-overlay")`. Add to `app.py:139` import block.

LOW-1: `BINDINGS = [Binding("escape", "dismiss", priority=True)]`
(mirror `SessionOverlay._legacy.py:121`). `action_dismiss` delegates to
`self.dismiss_overlay()`. No nav bindings — the overlay is read-only.

### Tests (3)

- `test_overlay_class_inherits_modal_mixin` — MRO order matches SessionOverlay
- `test_overlay_on_mount_bypasses_modal_mixin` — parent_on_mount walks past mixin
- `test_overlay_mounted_in_app_compose` — yielded with id `gquota-overlay`

---

## WIRE-GQ-WORKER-FETCH — Worker-thread fetch + thread marshal

### Problem

`agent/google_code_assist.py:143 _post_json` uses stdlib `urllib` (blocking)
and `agent/google_oauth.py:651 get_valid_access_token` may do a blocking
token refresh. Both must run off the event loop. The `agent/google_oauth.py`
load_credentials lives at `:468`, not `:465` — verified.

### Fix

`@work(thread=True)` method `_fetch_quota_worker()` (mirror pattern at
`_legacy.py:225-247`). The entire worker body MUST be wrapped in a
top-level try/except per CLAUDE.md `@work(thread=True)` rule — worker
exceptions are otherwise invisible to the event loop and leave the
overlay with a stuck spinner.

Structure:

```python
@work(thread=True)
def _fetch_quota_worker(self) -> None:
    from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
    try:
        from agent.google_oauth import get_valid_access_token, load_credentials, GoogleOAuthError
        from agent.google_code_assist import retrieve_user_quota, CodeAssistError
        try:
            access_token = get_valid_access_token()
        except GoogleOAuthError as exc:
            _scft(self.app, self._render_error, "auth", exc)
            return
        creds = load_credentials()
        project_id = (creds.project_id if creds else "") or ""
        try:
            buckets = retrieve_user_quota(access_token, project_id=project_id)
        except CodeAssistError as exc:
            _scft(self.app, self._render_error, "api", exc)
            return
        _scft(self.app, self._render_buckets, buckets, project_id)
    except Exception as exc:  # MED-1: catch-all so worker never dies silently
        _log.exception("GQuotaOverlay._fetch_quota_worker: unexpected failure")
        _scft(self.app, self._render_error, "unknown", exc)
```

`safe_call_from_thread` import path: `hermes_cli.tui.services._thread_utils`
(verified `_legacy.py:237`).

### Re-entrancy guard (MED-2)

`__init__` sets `self._fetch_inflight: bool = False`. `open_overlay()`:

- If `self._fetch_inflight` is True → just re-show the overlay
  (`add_class("--visible", "--modal")`, push_modal if not registered).
  Do NOT spawn a second worker. The existing worker will populate when
  it completes.
- Else set `self._fetch_inflight = True`, show overlay with a "Fetching…"
  Static placeholder, then call `self._fetch_quota_worker()`.

`_render_buckets` and `_render_error` both clear
`self._fetch_inflight = False` as their first statement after the
visibility guard (see MED-3).

### Tests (6)

- `test_worker_calls_get_valid_access_token` — mocked, asserts call
- `test_worker_passes_project_id_from_creds` — `creds.project_id` threaded into `retrieve_user_quota`
- `test_worker_marshals_buckets_via_scft` — `safe_call_from_thread` invoked with `_render_buckets`
- `test_worker_no_creds_passes_empty_project_id` — `load_credentials()` returns None → `project_id=""`
- `test_worker_unknown_exception_marshals_render_error_unknown` (MED-1) — raise `RuntimeError("boom")` from `retrieve_user_quota`; assert `_log.exception` called and `_scft` invoked with `_render_error, "unknown", exc`
- `test_reentrant_open_does_not_spawn_second_worker` (MED-2) — call `open_overlay()` twice while `_fetch_inflight=True`; assert `_fetch_quota_worker` invoked once

---

## WIRE-GQ-SLASH — `/gquota` slash dispatch

### Problem

`hermes_cli/tui/services/commands.py:64 handle_tui_command` has no
`/gquota` branch. `hermes_cli/commands.py:149` marks the command
`cli_only=True`, which the gateway-side dispatch at `cli.py:9878-9879`
honours. Forwarding to agent would currently no-op in TUI.

### Fix

In `handle_tui_command`, after the `/sessions` branch (`commands.py:117`),
add:

- `if stripped == "/gquota": app.query_one(GQuotaOverlay).open_overlay(); return True`
- Args present (e.g. `/gquota foo`) → `app._flash_hint("/gquota takes no arguments", 1.5)` and return True.

Drop `cli_only=True` from `hermes_cli/commands.py:149` so the command also
surfaces in TUI command palette listings. Keep `category="Info"`.

### Tests (3)

- `test_slash_gquota_opens_overlay` — `query_one(GQuotaOverlay).open_overlay` called
- `test_slash_gquota_with_args_flashes_hint` — `/gquota extra` triggers flash, does not open overlay
- `test_commands_registry_no_cli_only` — `CommandDef("gquota", ...)` has `cli_only is False`

---

## WIRE-GQ-AUTH-ERROR — `GoogleOAuthError` actionable flash

### Problem

If user is not signed in, `get_valid_access_token` raises `GoogleOAuthError`.
CLI prints a sign-in nudge (`cli.py:9279-9281`); TUI must mirror.

### Fix

`_render_error(kind: Literal["auth","api","unknown"], exc: Exception)`
(LOW-2: signature standardised across all three kinds).

First statement after MED-3 guard: `self._fetch_inflight = False`.

MED-3 dismiss-mid-worker guard at top of both `_render_buckets` and
`_render_error`:

```python
if not self.has_class("--visible"):
    self._fetch_inflight = False
    return
```

For `kind="auth"`: close overlay (`remove_class("--visible", "--modal")`,
pop_modal if registered) and call
`app._flash_hint(f"{exc} — Sign in via /model → Google Gemini (OAuth)", 3.0, level=_WARN)`.

### Tests (3)

- `test_auth_error_closes_overlay_and_flashes` — overlay hidden, flash called with nudge
- `test_auth_error_does_not_call_retrieve_user_quota` — worker exits before quota call
- `test_render_error_after_dismiss_is_noop` (MED-3) — overlay lacks `--visible`; `_render_error("auth", exc)` returns without flashing, clears `_fetch_inflight`

---

## WIRE-GQ-API-ERROR — `CodeAssistError` flash

### Problem

Mirror CLI line `cli.py:9286-9288`.

### Fix

`_render_error(kind="api", exc)` closes the overlay and flashes
`f"Quota lookup failed: {exc}"` at level `_WARN`.

### Tests (1)

- `test_api_error_closes_overlay_and_flashes` — flash text contains `"Quota lookup failed"`

---

## WIRE-GQ-EMPTY-TIER — Empty bucket list copy

### Problem

CLI prints "No quota buckets reported (account may be on legacy/unmetered
tier)" at `cli.py:9292`.

### Fix

`_render_buckets([], project_id)` populates overlay body with a single Static
"No quota buckets reported (account may be on legacy/unmetered tier)" and a
dismiss key hint. Does not flash.

### Tests (1)

- `test_empty_buckets_renders_legacy_tier_copy` — body Static text matches CLI line

---

## WIRE-GQ-PROGRESS-BAR — Bucket rendering

### Problem

Mirror `cli.py:9296-9309`: sort `(model_id, token_type)`, clamp
`remaining_fraction` to `[0.0, 1.0]`, width=20, glyphs `▓`/`░`, header
`f"{model_id} [{token_type}]"` if token_type, percent integer.

### Fix

`_render_buckets(buckets, project_id)` clears existing rows, mounts a
header `f"Gemini Code Assist quota  (project: {project_id or '(auto / free-tier)'})"`,
then one `Static` per bucket with body matching
`f"    {header:40s}  {bar}  {pct_str}"`.

MED-4: `reset_time_iso` suffix is **dropped** from this spec — CLI
does not render it; Rule 2 (simplicity) says no features beyond what
was asked. Flagged as follow-up (separate spec) if product wants it.

### Tests (2)

- `test_progress_bar_glyph_counts_match_fraction` — fraction=0.5 → 10 filled / 10 empty
- `test_progress_bar_sorted_by_model_then_token_type` — out-of-order input → stable sorted

---

## Implementation order

1. WIRE-GQ-OVERLAY-CLASS — scaffold widget
2. WIRE-GQ-PROGRESS-BAR + WIRE-GQ-EMPTY-TIER — render paths (pure, no I/O)
3. WIRE-GQ-WORKER-FETCH — worker + marshal
4. WIRE-GQ-AUTH-ERROR + WIRE-GQ-API-ERROR — error surfaces
5. WIRE-GQ-SLASH — wire dispatch last; flips `cli_only` only after rest works

---

## Test file layout

```python
# tests/tui/test_gquota_overlay.py

class TestOverlayClass: ...        # 3
class TestWorkerFetch: ...         # 6  (MED-1 + MED-2)
class TestSlashDispatch: ...       # 3
class TestAuthError: ...           # 3  (MED-3)
class TestApiError: ...            # 1
class TestEmptyTier: ...           # 1
class TestProgressBar: ...         # 2
# Total: 19
```

Mock `agent.google_oauth.get_valid_access_token`, `agent.google_oauth.load_credentials`,
`agent.google_code_assist.retrieve_user_quota`, and
`hermes_cli.tui.services._thread_utils.safe_call_from_thread`. Use
`SimpleNamespace` for `QuotaBucket` fixtures (dataclass at
`agent/google_code_assist.py:341`). No full app mount — overlay
instantiated standalone with a stub app exposing `_flash_hint` and
`query_one`.

---

## Out of scope

- Auto-refresh polling.
- Per-bucket reset countdown timer.
- Persisting quota snapshots to history.
- Wiring `/gquota` into the gateway (still cli_only at gateway level — only TUI surface added).
- `reset_time_iso` per-bucket suffix (MED-4 follow-up).

---

## Review responses (pass 1)

- **MED-1 (worker top-level try/except):** Accepted. WIRE-GQ-WORKER-FETCH worker body now wrapped in `try ... except Exception as exc` that calls `_log.exception(...)` and marshals `_render_error("unknown", exc)`. Test `test_worker_unknown_exception_marshals_render_error_unknown` added.
- **MED-2 (re-entrancy):** Accepted. `self._fetch_inflight: bool` introduced; `open_overlay()` returns early if inflight and just re-shows the overlay; `_render_buckets`/`_render_error` clear the flag. Test `test_reentrant_open_does_not_spawn_second_worker` added.
- **MED-3 (dismiss-mid-worker):** Accepted. Added explicit `if not self.has_class("--visible"): self._fetch_inflight = False; return` guard at top of both `_render_buckets` and `_render_error`. Test `test_render_error_after_dismiss_is_noop` added.
- **MED-4 (`reset_time_iso` enhancement):** Accepted. Dropped from WIRE-GQ-PROGRESS-BAR per Rule 2. Listed in Out of scope as follow-up.
- **LOW-1 (BINDINGS):** Accepted. `BINDINGS = [Binding("escape", "dismiss", priority=True)]` added to WIRE-GQ-OVERLAY-CLASS.
- **LOW-2 (`_render_error` signature):** Accepted. Standardised to `_render_error(kind: Literal["auth","api","unknown"], exc: Exception)`.
- **LOW-3 (`app._flash_hint` underscore):** No action (per reviewer).
- **LOW-4 (test count):** Recount: 3+6+3+3+1+1+2 = 19 (header + test layout updated; reviewer's count of 18 omitted MED-3 test).
