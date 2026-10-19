# Skin palette contract

This document owns skin syntax colors and their native export mapping.
The user approves retaining the existing palette, one explicit Base16 mapping,
and reference styling for missing colors on 2026-10-20. Native export remains
unimplemented; the [styling spec](../specs/2026-10-18-native-tools-styling-spec.md)
owns its implementation and acceptance. Rich Syntax retains its current owner.

## Existing syntax palette

SYN-1 owns the non-hex `syntax-theme` and `syntax-scheme` skin settings.
SYN-2 owns `SkinColors.resolve_syntax_palette()` in
`hermes_cli/tui/body_renderers/_grammar.py`. The method resolves the selected
`SYNTAX_SCHEMES` entry from `hermes_cli/skin_engine.py`; unknown schemes return
an empty palette. SYN-3 identifies bundled skin scheme selections. The
[historical spec](../specs/archive/2026-04-24-skin-palette-spec.md) is superseded;
its missing external path and branch instructions have no current authority.

## Native export mapping: SYN-N1

Capture the resolved CSS variables, `SkinColors`, and the resolved syntax
palette together on the event loop after successful CSS application. Read no
widget or CSS state in a worker. The bridge retains the generation and asset
lifecycle defined by the styling spec.

Define `resolve_native_palette(css_vars)` on `SkinColors` as the single owner
of native palette resolution and color canonicalization. Return the Base16
and syntax-scope tuples below, or `None` if any required value is missing or
invalid. Call `resolve_syntax_palette()` once; do not select a second scheme
or add native color defaults. The caller provides the committed CSS snapshot.

For CSS colors, accept only `#RGB` and `#RRGGBB`. Expand each short hex digit
and uppercase the result. For syntax entries, use `rich.style.Style.parse` to
extract an explicit foreground color and bold, italic, and underline flags.
Accept only an RGB foreground; reject terminal color indices, default colors,
backgrounds, links, and other enabled attributes. A missing attribute becomes
false. Serialize the RGB foreground as uppercase `#RRGGBB`. Reject alpha colors
instead of dropping alpha. No interpolation, blending, or new colors apply.
An unavailable palette selects reference styling before any native process.

### Base16 roles

Use these role assignments for the
[Base16 exchange format](https://github.com/tinted-theming/home/blob/main/styling.md).
`syntax.KEY` means the foreground from the resolved syntax entry; `css.KEY`
means a resolved CSS variable. Repeated colors are intentional: existing skins
need no new shades to fill all exchange slots. Base16 does not replace the
more specific syntax-scope colors below.

| Slot | Source |
| --- | --- |
| base00 | css.app-bg |
| base01 | css.surface |
| base02 | css.cursor-selection-bg |
| base03 | syntax.comment |
| base04 | SkinColors.muted |
| base05 | syntax.name |
| base06 | syntax.name |
| base07 | syntax.name |
| base08 | syntax.name_exception |
| base09 | syntax.number |
| base0A | syntax.name_class |
| base0B | syntax.string |
| base0C | syntax.keyword_type |
| base0D | syntax.name_function |
| base0E | syntax.keyword |
| base0F | syntax.string_escape |

Store Base16 entries as `(slot, color)` tuples in the table order. All listed
sources are required, including `SkinColors.muted` in the same RGB form.

### Syntax scopes

Emit the following `.tmTheme` rules in table order. A comma separates selectors
within one rule. The source supplies its foreground and supported font flags;
do not replace its foreground with a Base16 approximation. Every listed source
is required. Unknown extra syntax keys do not create native rules.

| Resolved syntax key | Native scope selector |
| --- | --- |
| name | variable |
| keyword | keyword, storage.modifier |
| keyword_type | storage.type, support.type |
| name_builtin | support.function, support.constant |
| name_class | entity.name.class, entity.name.type |
| name_function | entity.name.function |
| name_function_magic | support.function.magic |
| name_decorator | entity.name.function.decorator, meta.annotation |
| name_exception | support.type.exception |
| comment | comment |
| string | string |
| string_doc | string.quoted.docstring |
| string_escape | constant.character.escape |
| string_regex | string.regexp |
| number | constant.numeric |
| operator | keyword.operator |
| operator_word | keyword.operator.word |
| error | invalid |
| diff_deleted | markup.deleted |
| diff_inserted | markup.inserted |

Store each scope entry as `(selector, foreground, bold, italic, underline)`.
The tuple order matches the table; the flags are booleans. Emit the unscoped
theme default first, with base05 foreground and base00 background. For scoped
rules, write no background. Serialize `fontStyle` in `bold italic underline`
order, omitting disabled words; write an empty string when all flags are false.

## Verification owner

NT-T-AC2 in the styling spec owns native export acceptance. Extend its planned
`test_theme_bridge_emits_only_opaque_colors` to compare every slot and scope
with this contract for all bundled schemes. Include missing keys, unknown
schemes, alpha colors, indexed colors, invalid styles, and preserved font flags.
These checks remain unverified until implementation is authorized and tested.

## Changelog

- 2026-10-20: Replace the stale external pointer with this current owner.
  Record the user-approved palette direction and define native export roles,
  scope assignments, and fail-closed color resolution for styling review.
