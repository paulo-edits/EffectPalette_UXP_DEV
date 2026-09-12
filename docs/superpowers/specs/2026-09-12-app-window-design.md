# FX.palette app window (UI rewrite, phase 3)

Phase 3 of `2026-09-07-companion-qml-ui-rewrite-design.md`: the companion's secondary windows move
to QML. This spec supersedes two lines of that document — it merges the four secondary windows
into **one** window instead of porting them one by one, and live language switching (listed there
as out of scope) already shipped in phase 2.

Branch `ui/qml-rewrite`, on top of `14eaffe` (palette visual pass).

## Decisions (user, 2026-09-12)

| Decision | Choice | Evidence / reason |
| --- | --- | --- |
| Organisation | **One "FX.palette" window** with sections General · Shortcuts · Aliases · Diagnostics | Removes duplicated diagnostics (Settings tab + debug window) and windows opening windows (Shortcuts tab → editor; Aliases → picker). |
| Debug window and beta tooling | **Removed** | The user no longer uses them. |
| Logging | **Error log in the DEV build only**; the release build writes no log | DEV = running from source (`sys.frozen` false); release = the PyInstaller exe. |
| Window frame | **Our own title bar on a real Windows window** | Throwaway spike (scratchpad `spike_titlebar/probe_b2.py`): client area = whole window, correct hit-testing, DWM rounded corners + shadow (pixel-verified over magenta), exact size, maximise fits the work area; the user hand-tested drag, double-click, edge/corner resize, Aero snap, snap layouts, Win+arrows, minimise/restore, close — all fine (Alt+Space is taken by Raycast on the user's machine). Qt's `ExpandedClientAreaHint` (probe A) was rejected: Windows still draws its own caption over the content. |
| Saving | **Apply immediately**; problems shown inline on the row; no Save/Cancel, no blocking pop-ups | Modern settings behaviour (Windows 11, Raycast, VS Code). |
| Layout | **E — title bar across the top, labelled icon rail below** | Chosen from rendered variants (scratchpad `spike_windows/`, real QML, real theme and font). |

## The window

- **Frame.** A normal top-level Qt window (`WS_OVERLAPPEDWINDOW`: taskbar button, snap, resize),
  **not** always-on-top — it is an app window now. Opening it raises and activates it. Default
  920 × 620, minimum 760 × 520. Created on first open in the palette's QML engine, then kept alive
  and hidden on close, so reopening is instant and state (search text, selection) survives.
- **Title bar** (40 px, `Theme.surfaceRaised`): logo + "FX.palette" + a muted "Settings"; our own
  minimise, maximise/restore and close buttons (46 px each). Close hides the window.
- **Rail** (80 px): one item per section — drawn icon with the label underneath (`RailItem`), active
  item tinted with the accent. Order: General, Shortcuts, Aliases, Diagnostics.
- **Content**: section header (title + one-line description) and the section's cards, on the
  palette's theme (`Theme.qml`: colours, spacing, type, motion; `animationsEnabled` respected).
- **Entry points**: tray "Settings" → General; tray "Edit custom shortcuts" → Shortcuts; the
  Diagnostics "edit shortcuts" action → Shortcuts. The window exposes `showSection(name)`.

### Native chrome — `companion/window_chrome.py`

Productionises the spike. A `QAbstractNativeEventFilter` bound to one window handle:

- `WM_NCCALCSIZE` → the whole window is client area; when maximised, inset by
  `SM_CXFRAME + SM_CXPADDEDBORDER` for the window's DPI (Windows pushes that frame off-screen).
- `WM_NCHITTEST` → resize edges/corners (8 physical px, not when maximised), `HTCAPTION` over the
  title bar's free area, `HTMAXBUTTON` over our maximise button (Windows 11 snap-layouts flyout),
  `HTCLIENT` over the other buttons and the content.
- `WM_NCMOUSEMOVE` / `WM_NCMOUSELEAVE` / `WM_NCLBUTTONDOWN` / `WM_NCLBUTTONUP` → hover and click for
  the maximise button, because non-client clicks never reach Qt.
- DWM: immersive dark mode (system menu and snap flyouts dark), `DWMWCP_ROUND`, and
  `DwmExtendFrameIntoClientArea(0, 0, 1, 0)` for the shadow. After binding: `SWP_FRAMECHANGED`,
  then re-request the size (Qt reserved room for the frame that no longer exists).
- The **geometry decision** (point + window rect + title-bar metrics → hit code) is a pure function
  with unit tests; only the Win32 glue is exercised on-host. QML publishes the metrics it owns
  (title-bar height, button width) as window properties that the chrome reads.

## Sections

All four apply changes immediately. Each has a pure-Python view-model (`QObject`, no QML import)
fed by an injected services object — the palette's `QueryServices` pattern — so every rule is
tested headlessly against fakes.

### General

- **Language** (English / Português): applies live through the same path as the tray —
  `set_language` (saves), `QtEffectPalette.on_language_changed()`, tray `update_menu()`. The old
  "applies on next launch" note is removed.
- **Interface animations**: saved and applied live to `Theme.animationsEnabled` for the palette
  and this window (`PaletteMetrics.animationsEnabled` becomes a notifying property).
- **Reconstruct preset easing**: saved; `palette.reconstruct_easing_enabled` updated.
- **Start with Windows**: registry change; if Windows refuses, the switch reverts and the row
  shows an inline error.
- Read-only info rows: palette shortcut **Ctrl+Space** and quit shortcut **Ctrl+Q**, as keycaps.

### Shortcuts

- **Catalog** exactly as today's editor builds it: FX.palette actions (open palette, nest, select
  label group), each Premiere label, each alias, every effect / transition / preset / favorite /
  generic item; project items excluded; saved entries whose action is no longer in the catalog kept
  under "Custom". Sorted by category then name.
- **Search** (all tokens must match name + category + description) and a category filter that
  includes "Assigned only".
- **Rows**: name, category, keycaps (or "—"), and an enable switch when assigned.
- **Capture**: selecting a row and pressing Enter or clicking its shortcut cell opens
  "Press keys…". The combination is built in QML from the key event (Ctrl / Alt / Shift / Win +
  key; F1–F24 including F13–F24, digits, letters, punctuation, numpad) and validated by
  `parse_hotkey_shortcut`. Esc cancels; Backspace or Delete clears the assignment.
- **Validation, inline on the row**:
  - invalid combination → red, not saved;
  - reserved (**Ctrl+Space** palette, **Ctrl+Q** quit — today's editor mislabels Ctrl+Q as a
    "debug shortcut") → red, not saved;
  - already used by another FX.palette action → red, names that action, not saved;
  - bound in Premiere's keyboard profile → **saved**, with an amber note naming the Premiere
    command (today this is a "save anyway?" dialog).
- **Persisting**: each valid change writes `save_custom_hotkey_entries` and calls
  `HotkeyListener.reload()` (debounced ~300 ms so quick edits don't thrash registration). A
  combination Windows refuses to register is shown red on its row.
- Footer: "N commands · M assigned".

### Aliases

- **Rows**: alias (inline text field), target (the search query it resolves to), remove button;
  "Add alias" appends an empty row and focuses it.
- **Target picker**: a panel that slides over the section (not a separate window) — search +
  kind filter (All, FX.palette actions, Labels, Video effects, Audio effects, Transitions, Presets,
  Favorites, Generic items) + list; Enter or double-click picks, Esc closes. Source:
  `build_alias_target_catalog`.
- **Validation, inline on the row**: alias and target required, duplicate alias, alias cycle,
  target not found (`validate_alias_entries` + `resolve_action_query_items`). Only valid rows are
  written with `save_alias_entries`; an invalid row stays in the window, marked, until it is fixed
  or removed (it is not persisted, so quitting the app drops it).

### Diagnostics

- The `collect_diagnostics` checks as rows: status dot (OK / attention), name, details,
  recommendation, and the recommended action as a button: refresh catalog, edit shortcuts (→
  Shortcuts section), open Premiere's shortcut folder, open the data folder, import the preset
  catalog (the plugin's file picker; the result is shown inline), start Premiere (a hint only).
  Names and recommendations are translated through `tr` rather than today's inline dictionaries.
- **Reload catalogs from Premiere** — asks the plugin to resend its catalogs and reloads the local
  files (the debug window's one still-useful action).
- **Refresh** re-runs the checks; the version number is shown here (it left the sidebar).
- **DEV build only**: "Open log" and the log's path.

## Removed

- `QtDebugWindow`, `create_debug_window`, the tray items "Debug window", "Generate beta report" and
  "Open reports folder", their strings, the Ctrl+D debug hotkey and `ENABLE_DEBUG_HOTKEY`.
  `SystemTrayController` and `HotkeyListener` no longer take a debug window.
- The Premiere monitor (`_start_premiere_monitor`, `_monitor_premiere_shutdown`,
  `_show_beta_feedback_dialog`, `BETA_FEEDBACK_MIN_OPEN_SECONDS`, `PREMIERE_MONITOR_INTERVAL_MS` and
  its state) — it existed only for the "Premiere seems closed, generate a report?" prompt.
  `premiere_is_running` stays (Diagnostics uses it).
- `beta_report.py` entirely: report bundles, telemetry events, the session header. All 46
  `write_event` calls in `app.py` and the one in `uxp_execution_adapter.py` go.
- `QtSettingsCenter`, `QtHotkeyCatalogEditor`, `QtAliasTargetPicker`, and `show_message` once
  nothing calls it.
- Existing `Documents\FX.palette_Beta_Report` folders on users' machines are **left alone**; the app
  simply stops writing there.

## Logging — `companion/app_log.py`

- `log_exception(context, exc)` keeps today's 19 call sites (the same signature as
  `beta_report.log_exception`).
- DEV: appends to `companion/data/fxpalette.log`, capped at 256 KB (oldest half dropped), timestamp
  + context + traceback. `FX_PALETTE_LOG_DIR` overrides the folder (the tests point it at a temp
  directory, replacing `FX_PALETTE_REPORT_DIR` in `run_tests.py`). Added to `.gitignore`.
- Release (`sys.frozen`): every call is a no-op; nothing is written.

## Architecture

- **QML** (`companion/qml/`, same `Theme` singleton): `AppWindow.qml` (frame, title bar, rail,
  section host), `GeneralSection.qml`, `ShortcutsSection.qml`, `AliasesSection.qml`,
  `AliasTargetPanel.qml`, `DiagnosticsSection.qml`, and shared controls (`Switch`, `Select`,
  `TextField`, `Button`, `Keycap`, `SettingRow`, `Card`, `RailItem`, `ShortcutCapture`). They sit
  flat in `companion/qml/` beside the palette's files, using the same `import "."` + `qmldir`
  layout — the one already proven; a sub-folder would need a second `qmldir` reaching back to
  `Theme.qml`, which nothing has tested.
- **Python**: `settings_view_models.py` (`GeneralSettingsViewModel`, `ShortcutsViewModel` +
  `ShortcutCatalogModel`, `AliasesViewModel` + `AliasListModel` + `AliasTargetModel`,
  `DiagnosticsViewModel`), a `SettingsServices` protocol with `AppSettingsServices` in `app.py`
  wrapping the existing functions, `window_chrome.py`, `app_log.py`.
- **Engine**: `qml_host.py` owns one engine for both windows (shared `i18n`, `Theme`, metrics);
  `QmlPaletteHost` keeps its API, and the app window is loaded into the same engine on first open.
- **i18n**: all new strings go through `tr` / `i18n.t` with `i18n.retranslate`, so the window
  switches language live like the palette.

## Testing

- Headless view-model tests per section against fake services: catalog building and filtering,
  capture → validation outcomes (invalid, reserved, duplicate, Premiere collision), debounced save
  and reload, alias validation and persistence of valid rows only, diagnostic actions, live
  language / animations propagation.
- `window_chrome` hit-test geometry: pure unit tests (every edge and corner, caption, maximise
  button, other buttons, maximised state).
- QML: `AppWindow.qml` loads with zero warnings; section switching; capture via `QTest` key events
  (including F13 and Shift+Tab not stealing focus); inline states render; the alias panel opens and
  closes.
- `app_log`: writes and caps in DEV mode, no file in frozen mode.
- `npm run validate` green at every commit; renders checked before every hand-over.
- **Host test (required before merge)**: the window over Premiere; drag / resize / snap / snap
  layouts / maximise on a second monitor with a different scale; every section's changes taking
  effect live; shortcut capture of F13–F24 and a pt-BR keyboard's AltGr combinations; a Premiere
  shortcut collision warning; alias target picking; each diagnostic action; the packaged build
  writing no log.

## Build order

Each step is a commit that leaves a working app; the old dialogs stay in use until step 7.

1. `app_log.py` replaces `beta_report.py`; debug window, beta tray items, Ctrl+D and the Premiere
   monitor removed.
2. `window_chrome.py` + `AppWindow.qml` shell (title bar, rail, empty sections), not yet wired to
   the tray.
3. General section.
4. Shortcuts section (catalog, capture, validation, live reload).
5. Aliases section with the target panel.
6. Diagnostics section.
7. Tray entry points switch to the new window; `QtSettingsCenter`, `QtHotkeyCatalogEditor`,
   `QtAliasTargetPicker` and the leftover widget styling are deleted.

## Risks

1. **Shortcut capture fidelity.** `QKeySequenceEdit` handled layouts for us; QML key events on a
   pt-BR keyboard (AltGr, dead keys), numpad and F13–F24 need explicit mapping and a host test.
2. **Native chrome under mixed DPI.** The spike ran at 100 % scale; moving between monitors with
   different scales (`WM_DPICHANGED`) must keep the hit-test and the maximised inset right.
3. **Partial apply.** With no Save, a hotkey reload can fail after the file is written; the row
   shows it and the next valid change retries.
4. **Threads.** The tray runs on pystray's thread; every tray → window call goes through
   `_run_on_ui`, as the language switch already does.

## Out of scope

- The palette itself (phase 2 is done), the UXP plugin, the action allowlist.
- A switch for logging in release builds (a possible later `FX_PALETTE_LOG=1`).
- macOS; the translucency experiment; tray menu restructuring beyond the removals above.
