# TUI — Unknown-Slash UX Wiring Spec (TUI-WIRE-16)

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TUI-WIRE-16 (rewritten — original premise rejected)
**Test file:** `tests/tui/test_tui_wire_unknown_slash_ux.py`
**Estimated tests:** 12

---

## Summary

The original spec was built on a wrong premise: it assumed unknown slashes
silently forward to the agent. They do not. The actual dispatch path is:

1. `KeyDispatchService.dispatch_input_submitted` (services/keys.py:647) calls
   `CommandsService.handle_tui_command(text)`.
2. `handle_tui_command` (services/commands.py:64) walks its branches. On no
   match for an input starting with `/`, the tail block at
   `commands.py:242-252` flashes `"Unknown command — try /help for all
   commands"` and returns `False`.
3. The caller then re-checks via `_is_known_slash_command` (keys.py:26-54)
   against the widget-side oracle `inp._slash_commands` (populated by
   `InputPopulationService.populate_slash_commands`, input_population.py:20).
4. If invalid, keys.py:659 flashes `"Unknown command: /foo  (F1 for help)"`
   and returns. The agent never sees the input.

So today's bug is **a double-flash**, not a silent forward. The agent is
already blocked. This rewrite fixes the four real defects: double-flash,
two-oracle drift, no fuzzy suggestions, and no distinction between typos
vs. registered-but-unwired commands.

The original WIRE-UNK-3 fall-through control is dropped entirely — block is
already today's behaviour and is correct.

---

## WIRE-UNK-A — Collapse the double-flash to a single site

### Problem

For any unknown slash (e.g. `/hep`), the user sees **two** flashes back-to-back:

1. From `services/commands.py:250`:
   ```python
   app._flash_hint("Unknown command — try /help for all commands", 2.0, level=_WARN)
   ```
   Triggered when `resolve_command(cmd_name) is None` against the canonical
   `COMMAND_REGISTRY`.

2. From `services/keys.py:659`:
   ```python
   self.app._flash_hint(f"{err_msg}  (F1 for help)", 3.0)
   ```
   Triggered when `_is_known_slash_command` finds `cmd not in inp._slash_commands`.

The second flash has the actual command name (`Unknown command: /hep`); the
first is generic. Both fire in the same event loop tick, so the second
clobbers the first immediately — the user briefly sees text-A, then text-B,
which is jarring and uninformative.

### Fix

Remove the flash at `commands.py:242-252` entirely. Keep `handle_tui_command`
purely as a TUI-dispatch chokepoint; the unknown-slash UX is owned by the
caller site (`keys.py`) which already has the better context (the
widget-registry oracle, the actual command token, and the duration policy).

```python
# services/commands.py — replace lines 242-252 with:
# (nothing — fall through to `return False` and let keys.py handle UX)
return False
```

This deletes the entire `if re.match(r"^/[\w-]+", stripped):` block at
`commands.py:242-251`, including the now-unused `cmd_name` extraction and
the `resolve_command` import/call. The lines

```python
cmd_name = stripped.lstrip("/").split()[0]
from hermes_cli.commands import resolve_command as _resolve_command
in_registry = _resolve_command(cmd_name) is not None
```

become dead code once the flash they gate is removed; delete them in the
same hunk. Remove the `_resolve_command` import binding entirely (it has no
other consumer in `services/commands.py`). Verify post-edit with
`ruff check --select=F401,F841 hermes_cli/tui/services/commands.py`.

`keys.py:657-660` becomes the **single** flash site for unknown slashes. It
already has the cmd name and the F1 hint; WIRE-UNK-C extends it with
did-you-mean and WIRE-UNK-D adds the registered-but-unwired branch.

### Behavior table

| Input        | Before                                       | After                                  |
|--------------|----------------------------------------------|----------------------------------------|
| `/hep`       | Flash A then Flash B (double)                | Single flash (`Unknown command: /hep …`) |
| `/help`      | (handled by commands.py:132)                 | unchanged                              |
| `hello`      | no flash                                     | no flash                               |

### Tests (2)

- `test_unknown_slash_single_flash_only` — submitting `/hep` invokes
  `_flash_hint` exactly once. Patch both `commands.py` `_flash_hint` and
  `keys.py` `_flash_hint` (same `app._flash_hint` mock); assert
  `call_count == 1` and the message is the keys.py form.
- `test_handle_tui_command_no_flash_on_unknown` — call
  `CommandsService(stub_app).handle_tui_command("/hep")` directly; assert
  `stub_app._flash_hint.call_count == 0` and return value is `False`.

---

## WIRE-UNK-B — Reconcile the two "known slash" oracles

### Problem

Two registries are consulted in the unknown-slash path:

| Oracle                        | Populated by                                                | Read by                          |
|-------------------------------|-------------------------------------------------------------|----------------------------------|
| `COMMAND_REGISTRY` (canonical)| Static list in `hermes_cli/commands.py:89`                  | `commands.py:246` (`resolve_command`) |
| `inp._slash_commands` (widget)| `InputPopulationService.populate_slash_commands` (filters out `gateway_only`) | `keys.py:43`                     |

Today the widget oracle is **a strict subset** of the canonical registry:
`populate_slash_commands` skips `cmd.gateway_only`. So a `gateway_only`
command would resolve in registry but not in widget. There are also
`cli_only` and `tui_only` axes (commands.py:71-74) which the populator does
not filter — every non-gateway-only command goes in.

The bug is that the post-WIRE-UNK-A single oracle (`inp._slash_commands`) is
no longer the canonical one, so a command that's in `COMMAND_REGISTRY` but
filtered out (`gateway_only`) will be flagged "unknown" when it should be
"registered but not wired here" (Issue D's category).

### Fix

Treat the divergence as **intentional and document it explicitly**. The
widget oracle is "commands visible to this surface". The canonical registry
is "all commands the system knows about". The two should NOT be forced into
sync because:

- `gateway_only` commands genuinely should not autocomplete in the TUI.
- TUI-dispatched commands not yet in `populate_slash_commands` would silently
  start auto-completing if forced from registry.

Document in `hermes_cli/tui/services/keys.py` (above
`_is_known_slash_command`) and `input_population.py` (above
`populate_slash_commands`) that:

- `inp._slash_commands` is the **TUI surface oracle**: what this surface
  exposes to the user (autocomplete + submit-time gate).
- `COMMAND_REGISTRY` is the **system oracle**: full set including
  gateway-only and cli-only.
- WIRE-UNK-D uses the **difference** between them to detect the
  "registered but not wired in this surface" case.

Add a single helper to make the difference queryable without duplicating
filter logic:

```python
# hermes_cli/tui/services/_slash_oracle.py
from __future__ import annotations

def is_in_canonical_registry(cmd_name: str) -> bool:
    """True iff cmd_name exists in COMMAND_REGISTRY (any surface)."""
    try:
        from hermes_cli.commands import resolve_command
    except ImportError:  # il-ex-1-exempt: optional package in dev envs
        return False
    return resolve_command(cmd_name) is not None


def is_in_tui_surface(cmd_name: str, inp) -> bool:
    """True iff cmd_name is in the widget oracle (this surface)."""
    from hermes_cli.tui._composer_shared import _normalize_slash_key
    if inp is None:
        return False
    cmd = _normalize_slash_key(cmd_name if cmd_name.startswith("/") else f"/{cmd_name}")
    return cmd in getattr(inp, "_slash_commands", [])
```

Both Issue C and Issue D consume this module. Tests pin the divergence
contract.

### Tests (3)

- `test_tui_surface_subset_of_registry` — for every entry in
  `inp._slash_commands` (populated from real `COMMAND_REGISTRY`), assert it
  resolves in registry. Pins "widget ⊆ canonical".
- `test_gateway_only_in_registry_not_in_surface` — patch registry to include
  a `CommandDef("handoff", ..., gateway_only=True)`; run
  `populate_slash_commands`; assert `is_in_canonical_registry("handoff")` is
  True and `is_in_tui_surface("/handoff", inp)` is False.
- `test_oracle_helpers_normalise_case` — `is_in_tui_surface("/Help", inp)`
  is True when `/help` is registered (CMO5-3 normalisation contract). The
  test must exercise both branches of the leading-slash/bare disparity
  inside `is_in_tui_surface`: pass `"Help"` (bare) and `"/Help"` (slashed);
  both normalise via `_normalize_slash_key` (defined at
  `hermes_cli/tui/_composer_shared.py:13`, same import path as the
  production users at `services/commands.py:69` and `services/keys.py:38`)
  and resolve to `/help`. Pins the import path and the lead-slash branch
  inside the helper.

---

## WIRE-UNK-C — Fuzzy did-you-mean at the single flash site

### Problem

`keys.py:659` flashes `"Unknown command: /hep  (F1 for help)"` with zero
suggestions. The user has to open `/commands` overlay or hit F1 to recover.

### Fix

Add `difflib.get_close_matches` against the widget oracle
(`inp._slash_commands`) when the input prefix is `/`. Skill names live under
`$` (keys.py:662) and should NOT be mixed into `/` suggestions:

```python
# services/keys.py — replace lines 657-660 with:
is_valid, err_msg = _is_known_slash_command(text, inp) if inp is not None else (True, None)
if not is_valid:
    from hermes_cli.tui.services._slash_suggest import suggest_for_prefix
    hint = suggest_for_prefix(text, inp)
    suffix = f" — did you mean: {hint}?" if hint else "  (F1 for help)"
    self.app._flash_hint(f"{err_msg}{suffix}", 3.0)
    return
```

`_slash_suggest.suggest_for_prefix` is namespace-aware:

```python
# hermes_cli/tui/services/_slash_suggest.py
from __future__ import annotations
import difflib
from typing import Any

def suggest_for_prefix(text: str, inp: Any) -> str:
    """Return a formatted suggestion string, or '' when no matches."""
    if not text or inp is None:
        return ""
    prefix = text[0]
    if prefix not in ("/", "$"):
        return ""
    token = text.split()[0]
    bare = token.lstrip("/$").lower()
    if not bare:
        return ""
    if prefix == "/":
        pool = [c.lstrip("/") for c in getattr(inp, "_slash_commands", [])]
    else:  # prefix == "$"
        from hermes_cli.tui.app_constants import get_known_skills
        pool = list(get_known_skills())
    matches = difflib.get_close_matches(bare, pool, n=3, cutoff=0.6)
    if not matches:
        return ""
    return ", ".join(f"{prefix}{m}" for m in matches)
```

Also extend the `$skill` unknown branch at `keys.py:662-666` to call
`suggest_for_prefix`:

```python
if not name or name not in _get_known_skills():
    from hermes_cli.tui.services._slash_suggest import suggest_for_prefix
    hint = suggest_for_prefix(text, inp if 'inp' in locals() else None)
    suffix = f" — did you mean: {hint}?" if hint else "  (type $ to open picker)"
    self.app._flash_hint(f"Unknown skill: ${name}{suffix}", 3.0)
    return
```

### Behavior table

| Input         | inp._slash_commands             | Flash                                                       |
|---------------|---------------------------------|-------------------------------------------------------------|
| `/hep`        | `[/help, /history]`             | `Unknown command: /hep — did you mean: /help?`              |
| `/tols`       | `[/tools, /todo]`               | `Unknown command: /tols — did you mean: /tools, /todo?`     |
| `/xqzzy`      | `[/help]`                       | `Unknown command: /xqzzy  (F1 for help)`                    |
| `$myskil`     | skills=`{myskill}`              | `Unknown skill: $myskil — did you mean: $myskill?`          |
| `$xqzzy`      | skills=`{myskill}`              | `Unknown skill: $xqzzy  (type $ to open picker)`            |

### Tests (4)

- `test_suggest_for_prefix_slash_returns_close_match` — `/hep` against pool
  `[/help, /history]` returns `"/help"`.
- `test_suggest_for_prefix_dollar_does_not_mix_slash_pool` — `$hep` against
  slash pool `[/help]` and empty skill set returns `""` (no cross-namespace).
- `test_suggest_for_prefix_caps_at_three` — pool with 10 near-misses returns
  ≤3 entries.
- `test_unknown_slash_flash_appends_did_you_mean_when_match_exists` — full
  dispatch via stubbed `KeyDispatchService`; assert flash string matches
  did-you-mean format. Pair: `test_unknown_slash_flash_omits_suggestion_when_no_match`
  uses `/xqzzy` and asserts the legacy `(F1 for help)` suffix.

---

## WIRE-UNK-D — Distinguish "registered but not wired in this surface"

### Problem

The actual gap is commands that ARE in `COMMAND_REGISTRY` but flagged
`gateway_only=True`, so the populator (`input_population.py:28`) skips them
and they are absent from `inp._slash_commands`. A user typing such a
command on the TUI surface today gets flagged "unknown" by
`_is_known_slash_command`, but it IS registered — just not for this
surface.

Concretely, the `gateway_only` commands in `commands.py` today are (6 total
— verified via `grep -c "gateway_only=True" hermes_cli/commands.py`):

| Command       | Line       | Notes                                                                 |
|---------------|------------|-----------------------------------------------------------------------|
| `/approve`    | 116-117    |                                                                       |
| `/deny`       | 118-119    |                                                                       |
| `/sethome`    | 136-137    |                                                                       |
| `/commands`   | 325-326    | Collides with the TUI `/commands` that opens CommandsOverlay — verify this overlap is intentional during implementation. |
| `/restart`    | 328-329    |                                                                       |
| `/platform`   | 337-338    |                                                                       |

`/update` (commands.py:345) is **not** `gateway_only` — it has no such flag
and is excluded from this enumeration.

`/approve` is the canonical worked example throughout this issue. Submitting
`/approve` on the TUI today produces a generic `Unknown command: /approve`
flash, which is misleading — the command exists, it's just gateway-only.

### Out of scope: `cli_only` commands

`cli_only=True` commands (`/snapshot` line 113, `/handoff` line 107,
`/branch` line 105, `/personality` line 151, and many others) are **NOT
filtered** by `populate_slash_commands` — the populator only filters
`gateway_only`. So `cli_only` commands ARE present in `inp._slash_commands`,
pass `_is_known_slash_command`, and fall through to the normal handler
chain (`handle_tui_command` returns False; the input continues to whatever
downstream pipeline handles `cli_only` commands).

This spec does NOT address `cli_only` wiring. The `is_in_canonical_registry`
branch only fires for `gateway_only` commands (the registry-but-not-surface
delta). Wiring `cli_only` TUI handlers is a separate concern outside this
spec's scope.

### Fix

In the keys.py unknown-slash branch, before flashing the generic "unknown"
hint, check if the token resolves in the canonical registry. If yes →
flash a distinct "registered but not on TUI surface" hint:

```python
# services/keys.py — extended unknown branch:
is_valid, err_msg = _is_known_slash_command(text, inp) if inp is not None else (True, None)
if not is_valid:
    from hermes_cli.tui.services._slash_oracle import is_in_canonical_registry
    from hermes_cli.tui.services._slash_suggest import suggest_for_prefix
    token = text.split()[0]
    bare = token.lstrip("/")
    if is_in_canonical_registry(bare):
        self.app._flash_hint(
            f"{token} is registered but not yet wired in this TUI surface",
            3.0,
        )
        return
    hint = suggest_for_prefix(text, inp)
    suffix = f" — did you mean: {hint}?" if hint else "  (F1 for help)"
    self.app._flash_hint(f"{err_msg}{suffix}", 3.0)
    return
```

Order matters: registered-but-unwired check first (distinguishable signal),
fuzzy fallback second (typo recovery).

Note: the unwired-hint flash fires only on *typed* slash submission through
the input dispatch path. Scrim-driven invocation (e.g. `/approve` reached
via the approval scrim) bypasses `KeyDispatchService.dispatch_input_submitted`
and therefore does not flash the unwired hint. This is cosmetic and
intentional — the scrim path has its own UX.

### Behavior table

| Input         | In canonical reg? | In TUI surface? | Flash                                                       |
|---------------|-------------------|------------------|-------------------------------------------------------------|
| `/help`       | yes               | yes              | (handled earlier — no flash)                                |
| `/approve`    | yes (gateway-only)| no               | `/approve is registered but not yet wired in this TUI surface` |
| `/snapshot`   | yes (cli-only)    | yes              | (passes oracle — falls to normal handler, no flash here)    |
| `/hep`        | no                | no               | `Unknown command: /hep — did you mean: /help?`              |
| `/xqzzy`      | no                | no               | `Unknown command: /xqzzy  (F1 for help)`                    |

### Tests (3)

- `test_registered_gateway_only_flashes_unwired_hint` — using the real
  registry (no patch needed — `/approve` is genuinely `gateway_only=True`
  at `commands.py:116-117`), populate widget via the real
  `populate_slash_commands`, submit `/approve`; assert flash string
  contains `"/approve is registered but not yet wired in this TUI surface"`.
- `test_unknown_not_in_registry_flashes_didyoumean` — `/hep` (not in
  registry, not in surface) flashes did-you-mean form, NOT the unwired hint.
- `test_unwired_hint_takes_precedence_over_suggestion` — `/approve` is
  gateway-only AND patch widget pool so `/approve` is NOT in it but
  `/approval` IS (synthetic close-match). Submit `/approve`; assert flash
  is unwired hint, not the did-you-mean form (registry check fires first).

---

## Implementation order

1. **WIRE-UNK-B** first — `_slash_oracle.py` is a pure utility module with
   no dependencies on dispatch state. Land it with its 3 tests; **nothing
   in production consumes the helpers yet**. This is intentional: the
   helpers exist as dead exports for one commit so the reviewer can verify
   the contract and tests in isolation before A+D wires them in.
2. **WIRE-UNK-C** next — `_slash_suggest.py` is independent of A and D.
   Land with its 4 tests; **still nothing in production wires it**. Same
   staged-introduction pattern as B: helper-first, consumer-later. Do not
   raise dead-code flags against either module between commit 1/2 and
   commit 3 — the production consumer is added in step 3.
3. **WIRE-UNK-A** + **WIRE-UNK-D** in a single commit — both edit the same
   hunks in `services/keys.py` and `services/commands.py`. Splitting them
   would create a half-fixed intermediate (no flash from commands.py but
   keys.py still in old shape, or vice versa). This commit wires the B and
   C helpers into the keys.py branch. 5 tests (2 from A + 3 from D) land
   together. After this commit, every export in `_slash_oracle.py` and
   `_slash_suggest.py` has at least one production reader.

---

## Test file layout

```python
# tests/tui/test_tui_wire_unknown_slash_ux.py

class TestWireUnkADoubleFlash: ...        # 2 tests
class TestWireUnkBOracleReconciliation: ...# 3 tests
class TestWireUnkCDidYouMean: ...          # 4 tests
class TestWireUnkDRegisteredUnwired: ...   # 3 tests
# Total: 12 tests
```

Mocking strategy:

- `CommandsService` and `KeyDispatchService` instantiated against a
  `types.SimpleNamespace` app stub exposing `_flash_hint` (MagicMock), `ctx`,
  `cli`, and the small set of attrs touched by the branch.
- Widget `inp` stubbed as `SimpleNamespace(_slash_commands=[...], _slash_subcommands={})`.
- `hermes_cli.commands.resolve_command` patched with `monkeypatch.setattr`.
- `hermes_cli.tui.app_constants.get_known_skills` patched for `$` tests.
- No mounted DOM. No `pilot.press`. All tests synchronous.

---

## Review responses (pass 1)

The original spec's WIRE-UNK-1/2/3 were built on a wrong premise (silent
agent-forward). All originally-flagged HIGH/MED/LOW issues against that spec
are **addressed by rewrite — original premise rejected**:

| Original issue                                         | Disposition                                                       |
|--------------------------------------------------------|-------------------------------------------------------------------|
| H-1: "silent forward to agent on unknown slash"        | Rejected — keys.py:657 already blocks unknown slashes today.      |
| H-2: "config flag `unknown_slash_forward` semantics"   | Rejected — drop the flag entirely; block is already correct.      |
| H-3: "WIRE-UNK-3 return-value swap breaks contract"    | Moot — WIRE-UNK-3 deleted.                                        |
| MED: TTL cache for skill names                         | Dropped — `get_known_skills()` is already a live snapshot.        |
| MED: cross-namespace suggestion `/skill` vs `$skill`   | Addressed in WIRE-UNK-C (namespace-aware `suggest_for_prefix`).   |
| MED: "registered but not wired" identification         | Addressed in WIRE-UNK-D (canonical vs surface oracle check).      |
| MED: candidate pool source (`COMMAND_REGISTRY` vs widget) | Addressed in WIRE-UNK-B (documented divergence + helper module). |
| LOW: flash duration consistency                        | Addressed — all unknown-slash flashes are 3.0s at one site.       |
| LOW: case normalisation                                | Addressed in WIRE-UNK-B `is_in_tui_surface` via CMO5-3 helper.    |
| LOW: skill-name suggestion under `$`                   | Addressed in WIRE-UNK-C extension to `keys.py:662-666`.           |
| LOW: docs for config flag                              | Moot — flag deleted.                                              |

---

## Review responses (pass 2)

Pass 2 surfaced 6 issues (2 HIGH, 2 MED, 2 LOW). All addressed:

| Issue   | Disposition                                                                                                                                                                                                                          |
|---------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| HIGH-1  | Fixed. `/handoff` is `cli_only=True` (`commands.py:107-108`), not `gateway_only`. Worked example throughout WIRE-UNK-D swapped to `/approve` (`commands.py:116-117`, genuinely `gateway_only=True`). Behavior table, problem statement, and all three D-tests updated. Enumerated the real `gateway_only` commands in a table inside the problem statement so the reviewer can audit. (Note: pass-2 originally claimed 7 entries including `/update`; pass-3 review caught the off-by-one — `/update` lacks the flag. Corrected to 6 in pass-3 below.) |
| HIGH-2  | Acknowledged. Added explicit "Out of scope: `cli_only` commands" subsection in WIRE-UNK-D's problem statement. The populator (`input_population.py:28`) only filters `gateway_only`; `cli_only` commands ARE populated to the TUI surface and pass `_is_known_slash_command`. They fall to the normal handler chain, not this spec's unwired branch. Wiring `cli_only` TUI handlers is a separate concern. |
| MED-1   | Pinned. `_normalize_slash_key` is defined at `hermes_cli/tui/_composer_shared.py:13`. Same import path used at `services/commands.py:69` and `services/keys.py:38`. Test `test_oracle_helpers_normalise_case` extended to exercise both leading-slash (`"/Help"`) and bare (`"Help"`) inputs through `is_in_tui_surface`, pinning the lead-slash branch and the import path simultaneously. |
| MED-2   | Cleanup step added. WIRE-UNK-A now explicitly deletes the `cmd_name = stripped.lstrip("/").split()[0]` extraction, the `from hermes_cli.commands import resolve_command as _resolve_command` import binding, and the `in_registry` computation at `commands.py:243-248` along with the flash. Post-edit `ruff` check called out (`F401,F841`) so a dangling import or unused local fails CI. |
| LOW-1   | Verified. `_slash_oracle.is_in_tui_surface` calls `_normalize_slash_key` after coercing the input to a slash-prefixed form (`cmd_name if cmd_name.startswith("/") else f"/{cmd_name}"`). The widget oracle (`inp._slash_commands`) stores entries with leading slash. The CMO5-3 normalisation contract — single helper, lowercase + strip — is honoured. Test 9 was tightened in the MED-1 response to assert against both lead-slash and bare inputs explicitly. |
| LOW-2   | Documented. Implementation order section now flags that WIRE-UNK-B and WIRE-UNK-C land helpers ahead of consumers (one commit each). Step 3 (A+D) is the wiring commit; after that, every export has at least one production reader. Reviewer note added inline so dead-code scans between commits 1/2 and 3 are not raised as defects. |

---

## Review responses (pass 3)

Pass 3 surfaced 2 issues (1 HIGH, 1 LOW). Both addressed:

| Issue   | Disposition                                                                                                                                                                                                                          |
|---------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| HIGH-1  | Fixed. The pass-2 enumeration claimed 7 `gateway_only` commands and listed `/update`. Verified against `hermes_cli/commands.py` via `grep -c "gateway_only=True"` → **6**. `/update` (commands.py:345) has no `gateway_only` flag and was mislisted. Enumeration table in WIRE-UNK-D narrowed to the 6 real entries (`/approve`, `/deny`, `/sethome`, `/commands`, `/restart`, `/platform`) with corrected line numbers. Added an explicit note that `/update` is excluded. Flagged the `/commands` collision (the same token also opens CommandsOverlay in the TUI) for verification during implementation. Pass-2 disposition entry updated to record the off-by-one. |
| LOW-1   | Documented. Added a note in WIRE-UNK-D's "Fix" subsection that the unwired-hint flash fires only on typed slash submission through `KeyDispatchService.dispatch_input_submitted`. Scrim-driven invocation (e.g. `/approve` via approval scrim) bypasses that path and does not flash the hint — cosmetic and intentional. |
