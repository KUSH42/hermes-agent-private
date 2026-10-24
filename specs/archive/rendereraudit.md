Body Renderer Subsystem — Design / UX Audit                                              
                                                                                           
  Executive summary                                                                        
                                                                                           
  The body renderer family covers the right set of result kinds, but the visual grammar is 
  inconsistent across renderers, theme-awareness is partial (hardcoded hex + ANSI color  
  names mixed with $primary-style refs that often won't resolve in plain Text styles), and 
  several renderers silently lose information (DiffRenderer auto-collapses hunks with no 
  expand affordance, SearchRenderer drops surrounding context lines, TableRenderer happily
  mis-detects pipe-containing log output as a table). The streaming→final transition is the
   largest UX gap: code, JSON, YAML and write-file content all snap from plain ANSI to a
  Monokai-themed Syntax block at completion with zero acknowledgment, and Monokai itself
  ignores the user's terminal theme. The single highest-leverage change is a shared visual
  grammar (gutter, hunk separator, header line, dim/accent tokens) sourced from skin
  variables, applied uniformly so users learn the language once.

  ---
  ShellOutputRenderer
                                                                                           
  [R-S1] CWD line is invisible footer noise
  Severity: P2 · Observation: cwd: … appended at end of body in plain dim. Stripped from   
  every line then re-shown once in tiny grey at the bottom — easy to miss when scrolling,  
  and unrelated to the actual output. · User impact: Either ignored (lost context) or      
  distracting. · Recommendation: Move CWD into the header/breadcrumb of the ToolPanel, not 
  the body. If kept in body, render as a single ─ cwd: <path> ─ rule above the output, not
  a trailing line.

  [R-S2] No exit-code or stderr signal in body
  Severity: P1 · Observation: ShellOutputRenderer renders output_raw only. stderr_raw and
  exit_code from ToolPayload are not used. · User impact: Failed shell commands look       
  identical to successful ones inside the body; user must rely entirely on the header/chip.
   · Recommendation: When exit_code != 0, prepend a single accent-colored rule with exit N 
  and interleave stderr lines with a left gutter glyph (!) in $error — or at minimum render
   stderr as a dim-red trailing block.

  ---
  SearchRenderer
                                                                                           
  [R-Sr1] Context lines are silently discarded
  Severity: P1 · Observation: _parse_search_output only keeps lines matching \d+[:\-] then 
  content; ripgrep -C N context lines (line numbers separated by - are accepted, but they  
  are visually indistinguishable from match lines). · User impact: User can't tell which   
  line in a group is the actual hit vs surrounding context. · Recommendation: Distinguish :
   separator (hit) from - separator (context). Render hits with normal contrast and context
   lines dim, mirroring ripgrep's own scheme.

  [R-Sr2] Path header lacks file extension affordance and is wider than needed             
  Severity: P2 · Observation: <bold path>  N matches, with two spaces — neither
  right-aligned nor visually grouped. · User impact: Hard to scan many file groups, no     
  file-type cue. · Recommendation: One-line header: ▸ path/to/file.py · N with ▸ in      
  $accent, path bold, count dim. Reserve a leading icon column if you want category cues.  
                                                                                         
  [R-Sr3] VirtualSearchList loses query highlight                                          
  Severity: P1 · Observation: _build_lines_list produces plain strings (no Text.from_ansi
  payload of bolded query); only the <=100-hit build() path applies highlight_regex. · User
   impact: Cross >100 hits and the user loses the most useful affordance — the highlight 
  that tells them why this line matched. · Recommendation: Pre-highlight at list-build time
   (emit ANSI escapes around the match) so Text.from_ansi in on_mount retains the style. 

  [R-Sr4] VirtualSearchList navigation is undiscoverable, j/k only                         
  Severity: P1 · Observation: j/k bound, no PgUp/PgDn/Home/End, no Enter, no visible hint,
  no scrollbar, no "showing 1-N of M" footer. · User impact: User opens a >100-hit panel   
  and sees a static list; no idea it's scrollable, no way to jump to file. ·             
  Recommendation: Bind j/k, arrow up/down, pgup/pgdn, g/G, and enter (open file at line).  
  Add a sticky 1-line footer [j/k scroll · enter open · 234 hits]. Show a fake gutter    
  scrollbar.

  [R-Sr5] >100-hit threshold drops the path-grouping visual                                
  Severity: P2 · Observation: VirtualSearchList renders flat path  (N matches) strings, no
  rule between groups, no ability to collapse a group. · User impact: For 500 hits across  
  30 files, group boundaries get lost. · Recommendation: Render a sticky group header that
  "freezes" at the top while scrolling within a file group, or at minimum a colored rule   
  between groups.                                                                        

  ---
  DiffRenderer
              
  [R-D1] Auto-collapsed hunks have no expand affordance
  Severity: P0 · Observation: auto_collapse triggers at >40 lines or >3 hunks; collapsed   
  hunks are written as ── hunk @@ … @@ ── headers and the body skipped. _collapsed_hunks is
   tracked but never exposed. · User impact: User sees a header that looks expandable,     
  can't expand it, has no way to see the dropped lines short of re-running the tool. ·     
  Recommendation: Either (a) remove auto-collapse and rely on the panel's existing scroll,
  or (b) ship an expand affordance (key binding, click on the hunk header, [+N lines]
  clickable inline). Until expand exists, do not collapse.

  [R-D2] Hardcoded #1a3a1a / #3a1a1a backgrounds break on light themes                     
  Severity: P0 · Observation: Added/removed line backgrounds use hardcoded near-black
  hexes. · User impact: On a light terminal these become near-invisible dark patches; on a 
  transparent terminal they punch through the background. · Recommendation: Use          
  $success-muted / $error-muted skin vars (define if absent), or a low-saturation tint     
  derived from the skin's success/error tokens.                                          

  [R-D3] Word-diff strips intra-word punctuation and uses lossy splits                     
  Severity: P1 · Observation: _word_diff uses .split() then re-joins with single spaces —
  collapses runs of whitespace, drops tabs, removes punctuation grouping. · User impact:   
  Word-diff'd lines no longer match the source; copying produces a different string than 
  what was changed. · Recommendation: Tokenize on \b boundaries preserving whitespace runs,
   or use difflib on characters with grouping. At minimum, document the side-effect by   
  appending a small "(approximate)" hint when whitespace was normalized.

  [R-D4] No path/header treatment, no add/del summary                                      
  Severity: P1 · Observation: Only --- is rendered (bold path); +++ skipped. No +N -M line
  summary per file, no language indicator, no "stat" line. · User impact: User has to count
   +/- lines visually to know the size of the change. · Recommendation: Header line: <path>
    +A -B with path bold, +A in $success, -B in $error.                                    
                                                                                         
  [R-D5] Removed - lines render with a red - glyph but no consistent gutter                
  Severity: P2 · Observation: + and - are rendered inline as text style, no fixed-width
  gutter; context lines are dim with no leading character. · User impact: Lines wrap at    
  different effective indents; copy-paste includes the +/-. · Recommendation: 2-character
  fixed gutter ( +,  -,    for context), separate from copyable content.                   
                                                                                         
  ---
  CodeRenderer
                                                                                           
  [R-C1] Monokai is hardcoded and ignores skin
  Severity: P0 · Observation: Syntax(code, lexer, line_numbers=True, theme="monokai"). Same
   in streaming CodeRenderer.finalize_code and FileRenderer.finalize. · User impact: User  
  on a light skin sees a dark code box that punches through. The "syntax block looks like a
   foreign object" problem. · Recommendation: Pick the theme from a skin var               
  (ansi_dark/ansi_light/skin-provided pygments theme) and pass background_color="default"
  so the panel background shows through.

  [R-C2] Line numbers always on, even for short snippets                                   
  Severity: P2 · Observation: line_numbers=True unconditionally. · User impact: 3-line
  snippets get a 4-column gutter that exceeds the content. · Recommendation: Only enable   
  line numbers when len(code.splitlines()) >= 6 or the snippet came from a file with a   
  known offset. Otherwise drop them.                                                       
                                                                                         
  [R-C3] Fence detection drops indentation/strips content                                  
  Severity: P1 · Observation: _detect_lang_from_fence does code.endswith("```") then
  rstrip() — strips trailing newlines that may be meaningful (e.g. trailing whitespace     
  tests). Doesn't validate that ``` isn't inside a string. · User impact: Round-tripping 
  displayed code may differ from input. · Recommendation: Use a single regex anchored at   
  start-of-text and end-of-text; preserve trailing newlines exactly.                     

  [R-C4] No language label / origin shown                                                  
  Severity: P2 · Observation: User sees a syntax block with no indication of what language
  was guessed or what file it came from. · User impact: When detection is wrong (e.g. .h → 
  c for a C++ header), no way to tell. · Recommendation: Top-of-block dim line: python · 
  247 lines or path/to/file.py.                                                            
                                                                                         
  ---                                                                                      
  JsonRenderer
                                                                                           
  [R-J1] rich.pretty.Pretty is the wrong tool for JSON                                   
  Severity: P1 · Observation: Pretty(data, indent_guides=True) renders Python repr-style   
  ('key': 'value', True not true), not JSON. · User impact: User asked a tool that returned
   JSON, sees Python dict syntax — can't copy it back out as JSON. · Recommendation: Use   
  rich.json.JSON or Syntax(json.dumps(data, indent=2), "json", ...). This is a one-line fix
   with high payoff.                                                                     

  [R-J2] Silent fallback on parse failure produces a "did anything happen?" experience     
  Severity: P2 · Observation: On JSONDecodeError, returns plain Text(raw) with no
  indicator. · User impact: User wonders why the JSON renderer chose plain text — was      
  selection wrong? Is the JSON malformed? · Recommendation: Prepend a dim hint (JSON parse 
  failed at line N: …) then the raw text. Helps debugging classifier and tool output both. 
                                                                                         
  [R-J3] No collapse/expand for large objects                                              
  Severity: P2 · Observation: Pretty-prints the whole structure inline; a 5MB JSON response
   renders 50K lines. · Recommendation: For top-level arrays/objects beyond ~200 lines,    
  render the type+key summary with a [expand] affordance, or stream-paginate.            
                                                                                           
  ---                                                                                    
  TableRenderer
               
  [R-T1] False-positive table detection on log/code output containing |
  Severity: P1 · Observation: _detect_delimiter picks | whenever pipe count ≥ tab count —  
  Python ternaries, regex chars in text output, shell pipelines all qualify. The classifier
   upstream sets kind=TABLE; if it does so on something pipe-y but non-tabular, this       
  renderer happily builds a malformed table. · User impact: Useful text becomes a broken   
  Rich table with Col1, Col2 headers and ragged rows. · Recommendation: Add a sanity check
  before building: ratio of "rows with same column count" to total rows must exceed ~0.7.
  Otherwise fall back to FallbackRenderer.

  [R-T2] Col1, Col2… synthesized headers waste a row and look amateur                      
  Severity: P2 · Observation: When no header detected, columns are labeled Col1/Col2/etc. ·
   User impact: First visible row is fake content. · Recommendation: When no header is     
  detected, set show_header=False. Don't fabricate column names.                         
                                                                                           
  [R-T3] Numeric column detection is per-column boolean                                  
  Severity: P2 · Observation: A column with one non-numeric outlier (e.g., "N/A") becomes
  left-aligned. · Recommendation: ≥80% numeric cells → right-align; render "N/A" as dim.   
   
  ---                                                                                      
  LogRenderer                                                                            
             
  [R-L1] CSS-var styles defined but never used; ANSI fallbacks always win
  Severity: P0 · Observation: _LEVEL_STYLES declares "$primary", "$warning" etc. — but     
  build() reads from _LEVEL_COLORS ("blue", "yellow", "red"). The _LEVEL_STYLES dict is    
  dead code. · User impact: Log levels never adopt skin colors; ERROR is always Rich's     
  default red, not the skin's $error. · Recommendation: Text.append(token,                 
  style=Style(color=...)) won't resolve $vars (Rich doesn't know skins). Either (a) inject
  resolved colors at widget mount time using app.get_css_variables(), or (b) wrap the log
  in a Static with CSS classes (.log-error, .log-warn) and style via TCSS.

  [R-L2] Timestamp truncated to 19 chars, but the trailing milliseconds/timezone are lost  
  silently
  Severity: P2 · Observation: line_t.append(ts[:19], style="dim") — chops 2026-04-24       
  12:34:56.789Z to 2026-04-24 12:34:56. · User impact: Sub-second ordering and timezone    
  vanish. · Recommendation: Either preserve the full timestamp or hide it entirely
  (relative +0.123s); don't quietly truncate.                                              
                                                                                         
  [R-L3] No structural treatment of multi-line entries                                     
  Severity: P2 · Observation: Stack traces, JSON payloads inside log lines render as
  separate lines, each missing the timestamp/level. · Recommendation: Detect               
  indent-continuation; render continuation lines with a connecting gutter glyph (│) in dim.
                                                                                           
  ---                                                                                    
  FallbackRenderer
                                                                                           
  [R-F1] No indicator that this was a fallback
  Severity: P2 · Observation: Identical visual to ShellOutputRenderer minus the cwd line. ·
   User impact: Indistinguishable from "the system understood what this is." ·             
  Recommendation: When the classifier's confidence was low (<0.5) or kind is genuinely
  unknown, render a 1-line dim footer (unclassified · plain text). Helps debugging         
  classification and helps user understand why fancy rendering is absent.                

  ---
  EmptyStateRenderer
                    
  [R-E1] Static (no output) is a dead end
  Severity: P2 · Observation: Single dim string, no diagnostic context. · User impact: User
   can't tell if the tool succeeded with no output, failed silently, or stripped its own   
  output. · Recommendation: Combine the empty message with the exit code and elapsed time, 
  e.g. No matches · 0.34s · exit 0. This converts a void into a small diagnostic.          
                                                                                         
  [R-E2] Empty messages mix sentence case and parenthesized lowercase                      
  Severity: P2 · Observation: "No matches" (sentence) vs "(no output)" (parenthesized
  lowercase). · User impact: Looks unfinished. · Recommendation: Pick one. Recommended: No 
  output, No matches, Empty file, No content, No result — sentence case, no parens.      
                                                                                           
  ---                                                                                    
  Streaming → Final continuity
                                                                                           
  [R-X1] Plain ANSI → Monokai Syntax jump on completion is jarring
  Severity: P0 · Observation: ShellRenderer streams plain ANSI then on finalize swaps to a 
  Monokai Syntax block if the output is JSON/YAML. CodeRenderer (block) likewise.          
  FileRenderer rehighlights everything. · User impact: User watched 200 lines stream,      
  blinks, and the entire panel changes typography, color scheme, and background. ·         
  Recommendation: Either (a) skip the swap when the streamed output already had ANSI from
  the tool (avoid double-formatting), or (b) crossfade with a tiny "↻ rendered as JSON"
  1-line dim notice and use the same theme variables as the streaming path.

  [R-X2] Two SearchRenderer classes — streaming version doesn't share grouping             
  Severity: P1 · Observation: Streaming SearchRenderer (_LegacySearchRenderer) is excluded
  from __all__ and presumably renders per-line; the post-hoc SearchRenderer re-parses      
  everything with grouped path headers. · User impact: User sees a flat ANSI stream then it
   reformats into grouped headers with hit counts at completion. Two different visual      
  languages for the same data. · Recommendation: Have the streaming renderer emit at least
  the path-header line as soon as a new file is detected, so the final layout is a strict
  superset of the streaming layout, not a replacement.

  [R-X3] DiffRenderer is post-hoc only — streaming diff has no word-diff                   
  Severity: P2 · Observation: Streaming path uses FileRenderer.render_diff_line which only
  styles header paths. · User impact: User watching a long diff stream sees plain +/-      
  lines, then completion replaces them with word-diff'd, background-tinted lines. ·      
  Recommendation: Apply the same +/- line styling (gutter, dim context) during streaming;  
  only the word-diff overlay needs to wait for completion.                               

  ---
  Selection logic (pick_renderer)
                                 
  [R-P1] SHELL category hard-overrides specialized renderers
  Severity: P1 · Observation: if payload.category == SHELL and kind != EMPTY: return       
  ShellOutputRenderer. A bash -c "git diff" returns DIFF kind but is rendered as plain ANSI
   shell output. Same for cat large.json, rg --json …. · User impact: The richest, most    
  useful renderers never apply to the most common tool surface. · Recommendation: Drop the 
  category override entirely; let confidence decide. Or restrict the override to confidence
   < 0.8 so a high-confidence diff/json/search detection still wins.

  [R-P2] 0.7 confidence threshold has no visible reasoning                                 
  Severity: P2 · Observation: A 0.65-confidence SEARCH result falls to FallbackRenderer
  with no hint. · User impact: User can't tell whether classifier was uncertain or the data
   didn't match. · Recommendation: When 0.5 < confidence < 0.7, still pick the specialized
  renderer but render a 1-line dim header (detected: search · low confidence) so the user  
  can validate. Reduces the silent-failure mode.                                         

  [R-P3] Registry order vs specificity
  Severity: P2 · Observation: Registry: SEARCH, DIFF, JSON, TABLE, CODE, LOG, SHELL, EMPTY,
   FALLBACK. Each can_render already returns a single-kind match, so the order rarely      
  matters — but TABLE before CODE means a Python file that happens to have many | chars in
  classification metadata (it shouldn't, but if classifier is wrong) loses. ·              
  Recommendation: Order by specificity-of-evidence: DIFF > JSON > SEARCH > TABLE > CODE >
  LOG > SHELL > FALLBACK.

  ---
  Cross-cutting concerns
                        
  [R-G1] No shared visual grammar across renderers
  Severity: P1 · Observation: Path headers are bold (Search), bold no-prefix (Diff), absent
   (Code, Log). Group separators: blank line (Search), ── hunk … ── (Diff), absent         
  elsewhere. Gutters: 6-char dim+│ (Search), 1-char +/- (Diff), line_numbers integer column
   (Code), none (Log). · User impact: Every renderer feels like a different program.       
  Cognitive load adds up across a session. · Recommendation: Shared grammar doc: ▸ for   
  headers, │ for gutter, ── rules for sub-section separators, · for inline metadata
  separators. Apply uniformly.

  [R-G2] Color refs split across hex literals, ANSI names, and $vars                       
  Severity: P0 · Observation: #1a3a1a/#3a1a1a (Diff), "red"/"green"/"blue" (Diff, Log),
  "dim" (everywhere), $primary/$warning/... strings stored but not applied (Log). · User   
  impact: Theme switching changes some renderers and not others; transparent terminals get
  punched. · Recommendation: All color decisions go through skin vars resolved at          
  widget-mount time; ban hex literals and Rich color name strings from renderer code.    

  [R-G3] build() vs build_widget() divergence risk                                         
  Severity: P2 · Observation: ShellOutputRenderer, FallbackRenderer, SearchRenderer all
  duplicate the rendering logic between build() (Rich Text) and build_widget()             
  (CopyableRichLog with per-line write). · User impact: Future changes hit one path, not 
  both — already visible in SearchRenderer where build_widget for >100 hits skips the      
  highlight. · Recommendation: Default build_widget to                                   
  CopyableRichLog().write(self.build()) and only override when a fundamentally different
  widget is needed (VirtualSearchList). For Shell, write the single Text to the log once;
  don't re-loop per line.

  [R-G4] No copy / open-in-pager affordance documented in body                             
  Severity: P2 · Observation: CopyableRichLog presumably exposes a copy gesture, but
  nothing in the body advertises it. · Recommendation: Sticky 1-line dim footer per panel  
  [c copy · o open in $EDITOR] consistent across renderers.                              
                                                                                           
  [R-G5] No "truncated" indicator anywhere                                               
  Severity: P1 · Observation: No renderer shows what was elided. Diff hides hunks (R-D1),
  JSON renders everything, Search >100 silently changes widget. · User impact: Users       
  develop quiet distrust ("did I see everything?"). · Recommendation: Universal contract:
  any renderer that hides/elides MUST emit a final dim line (N more lines hidden · expand) 
  with the same wording everywhere.    
