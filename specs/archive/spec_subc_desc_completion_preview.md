# Composer / Completion — Slash Subcommand Description Preview Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Slash subcommand completion (e.g. `/anim <Tab>`) shows the
subcommand list but the SlashDescPanel has no description data — falls back
to em-dash for every subcommand even after `SPEC-AC-DESC` lands.
**Companion spec:** `spec_ac_desc_completion_preview.md` (must land first;
this spec depends on its `SlashCandidate.description` plumbing reaching
SlashDescPanel).
**Test file:** `tests/tui/test_subc_desc_completion_preview.py`
**Estimated tests:** 14

---

## Summary

`COMMAND_REGISTRY` defines per-command `subcommands: tuple[str, ...]` —
bare names only, no per-item description. At registry-build time
(`commands.py:330–347`) both the explicit `subcommands` field and the regex
extracted from `args_hint="[on|off|status]"` are flattened into a single
`SUBCOMMANDS: dict[str, list[str]]`. The explicit-subcommands loop
(`commands.py:331–333`) does `list(_cmd.subcommands)` — this must be
replaced with the normalized form or it will yield mixed `str | tuple` lists
once H1 widens the field type.

`_show_subcommand_completions` (`input/_history.py:340`) consumes that dict
and constructs `SlashCandidate(display=o, command=f"/{command} {o}")` — same
shape as the slash-command pre-AC-DESC code path: no description, no
args_hint, no keybind. `SlashCandidate.description` already exists
(`path_search.py:54`) because the companion spec (AC-DESC) has landed; the
SlashDescPanel currently renders title + em-dash for every subcommand
because no subcommand populates the description field yet.

This spec adds an optional per-subcommand description carried alongside the
existing list, threads it through `set_slash_subcommand_descriptions`, and
authors descriptions for the dozen subcommand groups where the names are not
self-evident (`/anim preset`, `/skills inspect`, `/curator pin`, etc.).
On/off/status triplets stay undocumented and continue to render the em-dash
fallback — that is correct, not a bug.

Three issues, no concept-doc edits, no new ASSIST modes.

---

## SUBC-DESC-H1 — `CommandDef.subcommands` carries optional descriptions

### Problem

`CommandDef.subcommands` is `tuple[str, ...]`:

```python
# hermes_cli/commands.py:51
subcommands: tuple[str, ...] = ()
```

There is no slot for "what does `/skills inspect` do" anywhere in the
registry. Adding a sibling field (`subcommand_descriptions: dict[str, str]`)
would split a single concept across two declarations and invite drift. Better
to widen `subcommands` itself to accept `str | tuple[str, str]` and normalise
at registry-build time.

### Fix

Allow each subcommand entry to be either a bare string (current behaviour) or
a `(name, description)` tuple. Two derived dicts are produced from the same
`subcommands` field:

```python
# hermes_cli/commands.py:42
@dataclass(frozen=True)
class CommandDef:
    ...
    subcommands: tuple[str | tuple[str, str], ...] = ()
```

```python
# hermes_cli/commands.py:330 — replace the existing explicit-subcommands
# loop (currently: SUBCOMMANDS[key] = list(_cmd.subcommands)) with:
SUBCOMMANDS: dict[str, list[str]] = {}
SUBCOMMAND_DESCRIPTIONS: dict[str, dict[str, str]] = {}

def _normalize_sub(item: str | tuple[str, str]) -> tuple[str, str]:
    if isinstance(item, tuple):
        return item
    return (item, "")

for _cmd in COMMAND_REGISTRY:
    if _cmd.subcommands:
        normalized = [_normalize_sub(s) for s in _cmd.subcommands]
        key = f"/{_cmd.name}"
        SUBCOMMANDS[key] = [name for name, _ in normalized]
        SUBCOMMAND_DESCRIPTIONS[key] = {n: d for n, d in normalized if d}

# args_hint pipe-fallback path (commands.py:338–347) is unchanged: those
# subcommands always carry empty descriptions because the args_hint string
# does not encode them.
```

`SUBCOMMANDS` keeps its existing shape (`dict[str, list[str]]`) so every
caller — `commands.py:1579/1682` (Discord autocomplete, ghost-text
suggestions), `services/theme.py:271` — continues to work without changes.

**`rebuild_lookups()` must mirror the module-level change.** The function at
`commands.py:259` also has the `SUBCOMMANDS.clear()` block with
`list(cmd.subcommands)`. Update it the same way:

```python
# commands.py:285 — inside rebuild_lookups(), replace the existing block:
SUBCOMMANDS.clear()
SUBCOMMAND_DESCRIPTIONS.clear()
for cmd in COMMAND_REGISTRY:
    if cmd.subcommands:
        normalized = [_normalize_sub(s) for s in cmd.subcommands]
        key = f"/{cmd.name}"
        SUBCOMMANDS[key] = [name for name, _ in normalized]
        SUBCOMMAND_DESCRIPTIONS[key] = {n: d for n, d in normalized if d}
# args_hint pipe-fallback loop below is unchanged.
```

Verify that no other site in `commands.py` calls `list(_cmd.subcommands)`
or iterates `_cmd.subcommands` and assumes elements are plain strings;
update any such site to use `_normalize_sub`. (The args_hint pipe-fallback
loop at `commands.py:340–347` is unaffected — it produces strings directly
from the regex match.)

### Behavior table

| `subcommands=` value                   | `SUBCOMMANDS["/cmd"]`        | `SUBCOMMAND_DESCRIPTIONS["/cmd"]`      |
|----------------------------------------|------------------------------|----------------------------------------|
| `("on", "off", "status")`              | `["on", "off", "status"]`    | `{}`                                   |
| `(("on", "Enable"), ("off", "Disable"))` | `["on", "off"]`            | `{"on": "Enable", "off": "Disable"}`   |
| `(("on", "Enable"), "off")`            | `["on", "off"]`              | `{"on": "Enable"}`                     |
| `()`                                   | not set                      | not set                                |
| derived from `args_hint="[a\|b]"`      | `["a", "b"]`                 | not set (no entry in dict)             |

### Tests (5)

- `test_normalize_string_subcommand_yields_empty_description` — `("on",)`
  produces `SUBCOMMANDS["/cmd"] == ["on"]` and
  `SUBCOMMAND_DESCRIPTIONS["/cmd"] == {}` (key present, empty dict; the
  dict comprehension `{n: d … if d}` filters out empty strings).
- `test_normalize_tuple_subcommand_yields_description` — `(("on", "Enable"),)`
  produces `SUBCOMMAND_DESCRIPTIONS["/cmd"] == {"on": "Enable"}`.
- `test_normalize_mixed_form_supports_partial_descriptions` — mix of strings
  and tuples; only the tuple entries appear in descriptions dict.
- `test_args_hint_derived_subcommands_have_no_descriptions` — pipe extraction
  path; assert no entry in SUBCOMMAND_DESCRIPTIONS for that command.
- `test_existing_string_only_registry_entries_unchanged` — load real registry,
  assert every previously string-only entry produces an empty inner dict (no
  AttributeError).

---

## SUBC-DESC-H2 — Plumb descriptions through to SlashCandidate

### Problem

`HermesInput` has setter `set_slash_subcommands(dict[str, list[str]])`
(`input/_history.py:166`) and `_show_subcommand_completions` constructs:

```python
# hermes_cli/tui/input/_history.py:351
candidates = [
    SlashCandidate(display=o, command=f"/{command} {o}")
    for o in options
]
```

`SlashCandidate.description` defaults to `""` → SlashDescPanel renders the
em-dash fallback (post-AC-DESC: "no description").

### Fix

Add a sibling setter and dict, and read it in the producer.

```python
# hermes_cli/tui/services/theme.py:271 — immediately after the existing
# inp.set_slash_subcommands(dict(SUBCOMMANDS)) call:
inp.set_slash_subcommands(dict(SUBCOMMANDS))           # already present
inp.set_slash_subcommand_descriptions(dict(SUBCOMMAND_DESCRIPTIONS))  # new
```

```python
# hermes_cli/tui/input/_history.py:166
def set_slash_subcommands(self, subcommands: dict[str, list[str]]) -> None:
    self._slash_subcommands: dict[str, list[str]] = subcommands

def set_slash_subcommand_descriptions(
    self, descriptions: dict[str, dict[str, str]],
) -> None:
    self._slash_subcommand_descriptions: dict[str, dict[str, str]] = descriptions
```

```python
# hermes_cli/tui/input/_history.py:340
def _show_subcommand_completions(self, command: str, fragment: str) -> None:
    from hermes_cli.tui.path_search import SlashCandidate
    subcommands = getattr(self, "_slash_subcommands", {})
    descs_by_cmd = getattr(self, "_slash_subcommand_descriptions", {})
    key = f"/{command}"
    options = subcommands.get(key, [])
    if not options:
        _apply_assist(self, AssistKind.NONE)
        return
    if fragment:
        options = [o for o in options if o.lower().startswith(fragment.lower())]
    sub_descs = descs_by_cmd.get(key, {})
    candidates = [
        SlashCandidate(
            display=o,
            command=f"/{command} {o}",
            description=sub_descs.get(o, ""),
        )
        for o in options
    ]
    if not candidates:
        _apply_assist(self, AssistKind.NONE)
        return
    self._set_overlay_mode(slash_only=True)  # type: ignore[attr-defined]
    self._push_to_list(candidates)
    _apply_assist(self, AssistKind.OVERLAY)
```

`getattr(..., {})` keeps the test fixture path safe when the new dict has
not been pushed.

### Behavior table

| Highlighted subcandidate | `SUBCOMMAND_DESCRIPTIONS` has entry | Panel body                          |
|--------------------------|-------------------------------------|-------------------------------------|
| `/anim preset`           | yes                                 | description from registry           |
| `/anim list`             | yes                                 | description from registry           |
| `/footer on`             | no (string-only entry)              | em-dash / "no description" fallback |
| `/voice tts`             | no (string-only entry; M1 leaves `/voice` undocumented) | em-dash / "no description" fallback |
| `/cron run`              | yes                                 | description from registry           |
| nonexistent parent       | parent missing from SUBCOMMANDS     | overlay does not open (existing)    |

### Tests (5)

- `test_subcandidate_carries_description_when_present` — fixture with
  `_slash_subcommand_descriptions={"/anim": {"preset": "Apply preset"}}`;
  assert pushed candidate has `description == "Apply preset"`.
- `test_subcandidate_empty_description_when_dict_missing_entry` — entry
  absent; assert `description == ""` (still triggers em-dash fallback in panel).
- `test_subcandidate_filters_by_fragment_preserves_description` — fragment
  `"pr"` against `["preset", "ambient"]`; assert only `preset` survives and
  carries its description.
- `test_set_slash_subcommand_descriptions_attribute_initialised` — call setter,
  assert `_slash_subcommand_descriptions` is the same dict object.
- `test_show_subcommand_completions_no_attr_uses_empty_dict` — `delattr`;
  assert no AttributeError and all candidates have `description == ""`.

---

## SUBC-DESC-M1 — Author descriptions for non-self-evident subcommands

### Problem

After H1 lands, `SUBCOMMAND_DESCRIPTIONS` is empty for every command — H1 is
a pure plumbing change. Most subcommand triplets (`on/off/status`,
`on/off/toggle`, `connect/disconnect/status`) are self-evident and do not
need descriptions; the em-dash fallback is correct for them.

But the registry has ~12 subcommand groups whose names do not communicate
intent. Without descriptions the user has to grep the codebase to learn what
`/curator pin` or `/kanban dispatch` do.

### Fix

Convert the bare-string subcommands tuple to a tuple of `(name, description)`
pairs for the following commands, leaving every other CommandDef entry
untouched:

```python
# /anim — explicit subcommands AND args_hint pipe extraction; only tuple form
# affects the explicit list. Pipe-derived names stay description-less.
CommandDef("anim", ..., subcommands=(
    ("on",        "Enable the animation overlay"),
    ("off",       "Disable the animation overlay"),
    ("toggle",    "Toggle the animation overlay"),
    ("config",    "Open the live tuning panel"),
    ("list",      "Show available engines and presets"),
    ("preset",    "Apply a named preset (minimal/balanced/immersive/hacker/zen)"),
    ("minimal",   "Apply the minimal preset"),
    ("balanced",  "Apply the balanced preset"),
    ("immersive", "Apply the immersive preset"),
    ("hacker",    "Apply the hacker preset"),
    ("zen",       "Apply the zen preset"),
    ("sdf",       "Switch to SDF rendering"),
    ("speed",     "Adjust animation speed"),
    ("ambient",   "Toggle ambient motion"),
    ("color",     "Set primary color"),
    ("gradient",  "Toggle gradient fill"),
    ("hue",       "Rotate hue"),
    ("size",      "Resize overlay"),
)),

# /skills
CommandDef("skills", ..., subcommands=(
    ("search",  "Search the catalogue for installable skills"),
    ("browse",  "Open the catalogue browser overlay"),
    ("inspect", "Show full SKILL.md metadata for a skill"),
    ("install", "Install a skill from the catalogue"),
)),

# /cron
CommandDef("cron", ..., subcommands=(
    ("list",   "Show all scheduled tasks"),
    ("add",    "Add a new scheduled task"),
    ("create", "Create a new schedule (alias of add)"),
    ("edit",   "Edit an existing schedule"),
    ("pause",  "Pause a schedule without removing it"),
    ("resume", "Resume a paused schedule"),
    ("run",    "Run a schedule immediately"),
    ("remove", "Delete a schedule"),
)),

# /curator
CommandDef("curator", ..., subcommands=(
    ("status",  "Show curator status"),
    ("run",     "Run curator pass now"),
    ("pause",   "Pause background curator runs"),
    ("resume",  "Resume background curator runs"),
    ("pin",     "Pin a skill so it is never archived"),
    ("unpin",   "Remove the pin from a skill"),
    ("restore", "Restore an archived skill"),
)),

# /kanban
CommandDef("kanban", ..., subcommands=(
    ("list",     "List tasks on the active board"),
    ("ls",       "Alias of list"),
    ("show",     "Show full details for a task"),
    ("create",   "Create a new task"),
    ("assign",   "Assign a task to a profile"),
    ("link",     "Link two tasks together"),
    ("unlink",   "Remove a task link"),
    ("claim",    "Claim a task for yourself"),
    ("comment",  "Add a comment to a task"),
    ("complete", "Mark a task complete"),
    ("block",    "Block a task on another"),
    ("unblock",  "Remove a task block"),
    ("archive",  "Archive a completed task"),
    ("tail",     "Tail recent board activity"),
    ("dispatch", "Dispatch a task to an agent"),
    ("context",  "Show full task context"),
    ("init",     "Initialise a new kanban board"),
    ("gc",       "Garbage-collect archived tasks"),
)),

# /effects (TTE engines — names are jargon)
CommandDef("effects", ..., subcommands=(
    ("beams",      "Sweeping beams"),
    ("binarypath", "Binary-stream path"),
    ("blackhole",  "Blackhole gravity collapse"),
    ("decrypt",    "Decryption sweep"),
    ("highlight",  "Highlight pulse"),
    ("laseretch",  "Laser etching"),
    ("matrix",     "Matrix rain"),
    ("overflow",   "Overflow cascade"),
    ("print",      "Typewriter print"),
    ("rain",       "Rainfall"),
    ("slide",      "Slide-in entrance"),
    ("sweep",      "Sweep transition"),
    ("synthgrid",  "Synthwave grid"),
    ("waves",      "Wave distortion"),
    ("wipe",       "Edge wipe"),
    ("list",       "Show all effects"),
)),
```

`/footer`, `/voice`, `/busy`, `/reasoning`, `/fast`, `/indicator`,
`/browser`, and any future `on/off/status`-style group **stay as bare
strings** — those names are self-evident; em-dash fallback is the right
behaviour and we do not want low-signal description noise.

### Behavior table

| Command          | Subcommands changed?    | Rationale                                  |
|------------------|-------------------------|--------------------------------------------|
| `/anim`          | yes                     | preset names are jargon                    |
| `/skills`        | yes                     | inspect/browse/install differ subtly       |
| `/cron`          | yes                     | add vs create vs edit needs disambiguation |
| `/curator`       | yes                     | pin/unpin/restore are domain-specific      |
| `/kanban`        | yes                     | 18 subcommands, all domain-specific        |
| `/effects`       | yes                     | TTE engine names are unfamiliar            |
| `/footer`        | no                      | on/off/status self-evident                 |
| `/voice`         | no                      | on/off/status self-evident; `tts` is an abbreviation but widely known tech shorthand — intentionally left undocumented             |
| `/busy`          | no                      | queue/steer/interrupt/status self-evident  |
| `/reasoning`     | no                      | level names self-evident                   |
| `/fast`          | no                      | normal/fast/status self-evident            |
| `/indicator`     | no                      | kaomoji/emoji/unicode/ascii self-evident   |
| `/browser`       | no                      | connect/disconnect/status self-evident     |

### Tests (4)

- `test_anim_preset_has_description` — load real registry; assert
  `SUBCOMMAND_DESCRIPTIONS["/anim"]["preset"]` is non-empty.
- `test_skills_inspect_has_description` — same shape for `/skills inspect`.
- `test_kanban_dispatch_has_description` — same for `/kanban dispatch`.
- `test_self_evident_groups_remain_undocumented` — assert
  `SUBCOMMAND_DESCRIPTIONS.get("/footer", {}) == {}` and same for `/voice`,
  `/busy`, `/reasoning`, `/fast`, `/indicator`, `/browser` (regression guard
  so the next contributor doesn't add noise).

---

## Implementation order

1. **SUBC-DESC-H1** first — registry-level normalisation; standalone, easy
   to verify in isolation, and unblocks the rest.
2. **SUBC-DESC-H2** second — needs H1's `SUBCOMMAND_DESCRIPTIONS` dict to
   exist; pure plumbing change with no user-visible effect until M1.
3. **SUBC-DESC-M1** last — content authoring; can be split into a follow-up
   PR if reviewer wants the plumbing change to merge alone first.

---

## Test file layout

```python
# tests/tui/test_subc_desc_completion_preview.py

class TestSUBCDescH1RegistryNormalization: ...   # 5 tests
class TestSUBCDescH2CompletionPlumbing: ...      # 5 tests
class TestSUBCDescM1AuthoredDescriptions: ...    # 4 tests
# Total: 14 tests
```

H1 tests construct ad-hoc `CommandDef` instances and run the normaliser
helper directly — no full registry rebuild required. H2 tests use a `_FakeInput`
shim — a minimal `unittest.mock.SimpleNamespace` (or bare class) with
`_slash_subcommands` and `_slash_subcommand_descriptions` dict attributes
pre-set; no real TextArea or Textual app dependency required. M1 tests load
`hermes_cli.commands.SUBCOMMAND_DESCRIPTIONS` from the real module after
import.

---

## Out of scope (do not bundle)

- Per-skill subcommand descriptions (`$skill arg`) — skills do not declare
  subcommand schemas; nothing to source from.
- Per-subcommand `args_hint` (e.g. `/cron add <expr> <cmd>`) — would require
  a third dict and a richer rendering line; defer until a user complaint.
- Reformatting the SlashDescPanel for subcommand kind (`/cmd sub` is longer
  than `/cmd` alone and may overflow on narrow terminals) — handle in the
  panel-overflow audit, not here.
- Migrating `args_hint`-derived subcommands (e.g. `/voice` extracted from
  `[on|off|tts|status]`) to explicit tuple form — orthogonal cleanup; the
  pipe-fallback path stays as documented rationale.
- Concept-doc edits (`composer-concept.md` ASSIST frame is unchanged; this is
  inside the existing `--slash-only` overlay).
