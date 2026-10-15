# /model overlay — background model catalog cache

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** `/model` overlay lags when browsing providers
**Test file:** `tests/tui/test_model_picker_cache.py`
**Estimated tests:** 18

---

## Summary

Browsing providers in the `/model` overlay blocks the UI because
`_populate_model_list` calls `provider_model_ids()` synchronously on the
Textual main thread. Several providers (`openai-codex`, `copilot`, `nous`,
`stepfun`, `anthropic`) make live network calls even with
`force_refresh=False` — there is no in-memory cache guard for them. The fix
is a per-provider in-memory cache in `ConfigOverlay` populated by a
background worker, so every highlight event reads from cache and never
touches the network on the main thread.

---

## MPC-H1 — `_populate_model_list` blocks UI on provider highlight

### Problem

`config.py:652` calls `_populate_model_list(slug, current)` inside
`on_option_list_option_highlighted` — a synchronous Textual event handler
that runs on the main thread.

`_populate_model_list` (line 391-394) calls:

```python
from hermes_cli.models import provider_model_ids
models = list(provider_model_ids(provider, force_refresh=False))
```

`provider_model_ids` is not a pure cache lookup. For providers with no
in-memory cache the first call makes a blocking network request:

| Provider | Network call | Typical latency |
|---|---|---|
| `openai-codex` | `resolve_codex_runtime_credentials` + Codex API | 300–2000 ms |
| `copilot` | `_fetch_github_models` via GitHub API | 200–800 ms |
| `nous` | `fetch_nous_models` via Portal API | 200–1500 ms |
| `stepfun` | `fetch_api_models` | 200–1000 ms |
| `anthropic` | `_fetch_anthropic_models` | 200–800 ms |
| `openrouter` | `fetch_openrouter_models` | 300–1500 ms (first call only) |

Every arrow-key movement in the provider list fires this code.

### Fix

Add a `_model_cache: dict[str, list[str]]` field to `ConfigOverlay.__init__`
and a background worker `_prefetch_all_providers` that populates it at
overlay open time. `_populate_model_list` reads from cache; if the entry is
missing it shows a `["⟳ loading…"]` placeholder and fires a targeted
per-provider background fetch.

**`ConfigOverlay.__init__` addition:**

```python
self._model_cache: dict[str, list[str] | list[dict]] = {}
self._provider_list_cache: list[dict] | None = None
self._model_prefetch_done: bool = False
self._browsed_provider: str = ""
```

`_model_cache` stores per-provider model ID lists. `_provider_list_cache` is a
separate field for the `list_available_providers()` result (typed `list[dict]`,
cannot share the `list[str]` cache without a type cheat). `_browsed_provider`
tracks the currently-highlighted provider slug so the targeted fetch worker can
decide whether to repopulate after completion.

**New worker (added to `ConfigOverlay`):**

```python
from textual.worker import work

@work(thread=True, name="model-catalog-prefetch")
def _prefetch_all_providers(self) -> None:
    from hermes_cli.models import list_available_providers, provider_model_ids
    try:
        providers = list_available_providers()
    except Exception:
        _log.warning("_prefetch_all_providers: list_available_providers failed", exc_info=True)
        return  # _model_prefetch_done stays False; next open will retry
    self._provider_list_cache = providers
    for p in providers:
        slug = p["id"]
        if slug in self._model_cache:
            continue
        try:
            ids = list(provider_model_ids(slug, force_refresh=False))
        except Exception:
            _log.warning("_prefetch_all_providers: provider_model_ids(%r) failed", slug, exc_info=True)
            continue  # Don't cache failure; targeted fetch will retry on highlight
        self._model_cache[slug] = ids
    self._model_prefetch_done = True  # set even if some providers failed; partial cache is valid
```

**Partial-success behaviour:** `_model_prefetch_done` is set `True` even when
individual provider fetches fail. Failed providers are **not** stored in
`_model_cache` (the `continue` skips the store). On next highlight of a failed
provider, `_populate_model_list` sees a cache miss, shows the placeholder, and
fires a targeted fetch — so the user always gets a retry path. Providers that
succeeded stay cached and are skipped by the `if slug in self._model_cache:
continue` guard on re-open.

**`_browsed_provider` update site — in `on_option_list_option_highlighted`** (before calling `_populate_model_list`):

```python
def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
    slug = ...  # extract provider slug from event (existing logic)
    self._browsed_provider = slug   # NEW: track before async fetch
    self._populate_model_list(slug, current)
```

**Worker kick-off — in `show_overlay`** (right after `self._refresh_active_tab()`):

```python
running = {w.name for w in self.workers if not w.is_done}
if not self._model_prefetch_done and "model-catalog-prefetch" not in running:
    self._prefetch_all_providers()
```

(The dedup guard is defined here rather than in MPC-L1 because it is needed from
the start; MPC-L1 only adds tests for it.)

**Updated `_populate_model_list`** — replace the `provider_model_ids` call.
The new `configured_models` parameter defaults to `None`; all existing call
sites remain valid without changes since the old signature had no third argument.

```python
def _populate_model_list(
    self,
    provider: str,
    current_model: str,
    configured_models: list[str] | None = None,
) -> None:
    models = list(configured_models or [])
    if not models:
        cached = self._model_cache.get(provider)
        if cached is not None:
            models = list(cached)
        else:
            # Cache miss: show placeholder and kick off targeted fetch
            models = ["⟳ loading…"]
            worker_name = f"model-catalog-fetch-{provider}"
            if worker_name not in {w.name for w in self.workers if not w.is_done}:
                self.run_worker(
                    self._fetch_provider_models,
                    provider,
                    current_model,
                    thread=True,
                    name=worker_name,
                )
    # ... rest unchanged (current_model insert, OptionList populate)
```

**Targeted per-provider fetch worker:**

The worker cannot use a static `name=` string because multiple providers can be
fetched concurrently; per-provider names allow Textual's `WorkerManager` to dedup
by provider without cancelling unrelated fetches. Use `run_worker` at the call
site instead of the decorator form so the name can be dynamic.

`_fetch_provider_models` is a **plain method** — never call it directly, only
via `run_worker(..., thread=True)`. All network I/O and `call_from_thread`
happen on a worker thread, not the main thread.

```python
def _fetch_provider_models(self, provider: str, current_model: str) -> None:
    # MUST be called via run_worker(thread=True) — not directly
    from hermes_cli.models import provider_model_ids
    try:
        ids = list(provider_model_ids(provider, force_refresh=False))
    except Exception:
        _log.warning("_fetch_provider_models(%r) failed", provider, exc_info=True)
        return  # Don't cache failure; next highlight will retry via targeted fetch
    self._model_cache[provider] = ids
    # Repopulate only if provider is still the one being browsed
    if self._browsed_provider == provider:
        self.call_from_thread(self._populate_model_list, provider, current_model)
```

**Failure semantics:** on exception, the method returns early without storing
an entry. A missing key = cache miss = placeholder shown again if user
re-highlights this provider, which triggers another targeted fetch. This avoids
silently pinning a `[]` entry for a temporarily-unreachable provider.

**`current_model` staleness:** the `current_model` value passed into the worker
is captured at cache-miss time. Implementers must **not** re-read it from widget
state inside the worker thread. Using the captured value is intentional —
`_browsed_provider` guards against the wrong provider being populated; if the
selection cursor has moved, the repopulated list will simply re-highlight the
previously-selected model, which is acceptable and visually indistinguishable
from normal behaviour.

Per-provider worker names (`"model-catalog-fetch-{provider}"`) prevent duplicate
fetches for the same provider while allowing concurrent fetches for different
providers. The dedup guard is inlined into `_populate_model_list`'s cache-miss
branch (see snippet above).

**Thread-safety note:** `_model_cache` dict writes from worker threads are
GIL-serialized in CPython. Two concurrent workers writing the same key
(prefetch + targeted fetch for the same provider) produce an idempotent
double-write. A double `call_from_thread(_populate_model_list)` may fire in
that case, causing two rapid list refreshes — this is visually harmless and
not worth a lock. This behaviour is intentionally accepted.

### Behavior table

| Scenario | Before | After |
|---|---|---|
| Arrow to un-cached provider | UI freezes 200–2000 ms | Instant placeholder; list fills async |
| Arrow to cached provider | UI freezes (repeated) | Instant list from cache |
| Open overlay, tab to Model | Synchronous fetch for current provider | Prefetch worker starts; current provider may already be cached |
| `force_refresh=False` on already-cached provider | Re-runs network code | Returns from `_model_cache` immediately |

### Tests (7)

- `test_populate_uses_cache_when_warm` — `_model_cache` pre-populated; `provider_model_ids` never called
- `test_populate_shows_placeholder_on_miss` — cache empty; OptionList contains `"⟳ loading…"`
- `test_populate_kicks_off_fetch_on_miss` — cache empty; `_fetch_provider_models` worker scheduled
- `test_fetch_worker_stores_in_cache` — worker runs; `_model_cache[provider]` populated
- `test_fetch_worker_repopulates_if_still_browsed` — provider unchanged; `_populate_model_list` called from thread
- `test_fetch_worker_skips_repopulate_if_provider_changed` — `_browsed_provider` changed; no call
- `test_prefetch_worker_fills_all_providers` — `list_available_providers` returns 3 slugs; all three in cache after worker

---

## MPC-M1 — Prefetch not re-run when overlay is closed/reopened after cache invalidation

### Problem

`_model_prefetch_done = True` is a permanent flag. If a user authenticates
to a new provider mid-session, the prefetch will never re-run and the new
provider won't appear in the model list.

### Fix

Reset `_model_prefetch_done = False` in `dismiss_overlay` so the next
`show_overlay` re-evaluates. The cache itself (`_model_cache` and
`_provider_list_cache`) is **not** cleared — cached entries stay valid; only
newly-appearing providers will be fetched.

```python
def dismiss_overlay(self) -> None:
    self._model_prefetch_done = False   # allow re-run on next open
    # ... rest unchanged
```

**In-flight worker race:** if the prefetch worker is still running when
`dismiss_overlay` is called (user opened and immediately closed), the worker
will eventually write `_model_prefetch_done = True` after the reset. This is
accepted: the stale `True` only suppresses one prefetch on the *next* reopen;
since `_model_cache` is already partially populated, the suppressed re-run is
harmless. Cancelling the in-flight worker is not required.

**Call site audit** — every dismissal path must go through `dismiss_overlay`:
`ConfigOverlay` inherits `ModalOverlayMixin`; dismissal routes through
`action_dismiss` → `dismiss_overlay`. Implementer must run:

```
git grep -n 'config_overlay.*\.remove\(\)\|pop_modal.*config' hermes_cli/
```

and confirm 0 results that bypass `dismiss_overlay`. A test also covers this:
see `test_dismiss_resets_prefetch_flag` (verifies the reset runs on every
dismiss path the overlay exposes).

### Tests (3)

- `test_dismiss_resets_prefetch_flag` — `dismiss_overlay()` sets `_model_prefetch_done = False`
- `test_reopen_starts_prefetch_again` — open → dismiss → reopen; prefetch worker called twice
- `test_cache_retained_across_reopen` — cached provider not re-fetched on second open

---

## MPC-M2 — `list_available_providers` called on main thread at overlay open

### Problem

`_populate_provider_list` (line 358) calls `list_available_providers()` on
the main thread. That function calls `get_auth_status(pid)` for every
provider in `CANONICAL_PROVIDERS` (34 entries) — each does a filesystem
read or light network probe. Aggregate cost is measurable (50–200 ms).

### Fix

Use the separate `_provider_list_cache: list[dict] | None` field introduced in
MPC-H1 (not `_model_cache` — the type mismatch is avoided entirely). Populate
it in `_prefetch_all_providers` before the per-provider loop (already shown in
H1). Read from it in `_populate_provider_list`.

```python
# In _populate_provider_list:
def _populate_provider_list(self, active_provider: str) -> None:
    providers = self._provider_list_cache
    if providers is None:
        # Cache miss: prefetch not done yet — fall back to synchronous call.
        # This is intentional degraded behaviour on first open before the
        # prefetch worker finishes; subsequent opens hit the cache.
        try:
            from hermes_cli.models import list_available_providers
            providers = list_available_providers()
        except Exception:
            _log.warning("_populate_provider_list: list_available_providers() failed", exc_info=True)
            providers = []
    # ... rest unchanged
```

### Tests (4)

- `test_provider_list_from_cache` — `_provider_list_cache` populated; `list_available_providers` not called
- `test_provider_list_fallback_when_cache_empty` — `_provider_list_cache is None`; falls back to live call
- `test_prefetch_stores_provider_list` — prefetch worker stores result in `_provider_list_cache`
- `test_provider_list_fallback_logs_warning` — live call raises; `_log.warning` called, empty list used

---

## MPC-L1 — Worker name collisions on rapid open/close

### Problem

If the user highlights different providers in rapid succession, concurrent
`_fetch_provider_models` calls for the same provider can both write to
`_model_cache[provider]` and both call `call_from_thread(_populate_model_list)`.
The prefetch dedup guard (already defined in MPC-H1's `show_overlay` snippet)
handles the `_prefetch_all_providers` case. The targeted-fetch dedup guard
(already defined in MPC-H1's `_populate_model_list` cache-miss path using
`f"model-catalog-fetch-{provider}"` names) handles the per-provider case.
This section adds tests to verify both guards work correctly.

### Tests (4)

- `test_no_duplicate_prefetch_worker` — `show_overlay` called twice while first prefetch still running; prefetch worker launched exactly once
- `test_second_open_after_done_skips_worker` — `_model_prefetch_done=True`; no prefetch worker started
- `test_second_open_after_reset_starts_worker` — `_model_prefetch_done=False` (after dismiss); prefetch worker started
- `test_targeted_fetch_no_duplicate` — `_populate_model_list` called twice for same provider with first fetch still running; `run_worker` called exactly once (name guard prevents second)

---

## Implementation order

1. **MPC-H1** — core fix; introduces `_model_cache`, `_provider_list_cache`, `_browsed_provider`, both workers, and both dedup guards
2. **MPC-M2** — provider list cache; uses `_provider_list_cache` from MPC-H1
3. **MPC-M1** — dismiss reset; trivial add after H1 exists
4. **MPC-L1** — tests only; guards defined in MPC-H1

---

## Test file layout

```python
# tests/tui/test_model_picker_cache.py

class TestPopulateUsesCache:       # 7 tests  (MPC-H1)
class TestProviderListCache:       # 4 tests  (MPC-M2)
class TestDismissReset:            # 3 tests  (MPC-M1)
class TestWorkerDedup:             # 4 tests  (MPC-L1)
# Total: 18 tests
```

All tests use `types.SimpleNamespace` stubs and `unittest.mock.patch` on
`hermes_cli.models.provider_model_ids` / `list_available_providers`.
No full app mount required; `ConfigOverlay` can be constructed standalone
with `_FakeApp` from the existing test helpers.
