# App Window, Plan A (logging, chrome, shell, General) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the beta tooling with a DEV-only error log, and stand up the new FX.palette app window (custom title bar, labelled rail) with a working General section.

**Architecture:** `app_log.py` replaces `beta_report.py`. `window_chrome.py` gives a QML window our own title bar on a real Windows window (pure hit-test geometry + a native event filter). `AppWindow.qml` loads into the palette's QML engine on first open; sections bind to pure-Python view-models fed by an injected services object. Until Plan D the old dialogs stay in use; the new window is reachable from a DEV-only tray item.

**Tech Stack:** Python 3.14, PySide6 6.11.1 (QtQml, QtQuick), QML, ctypes (user32, dwmapi), `unittest` with offscreen Qt.

**Spec:** `docs/superpowers/specs/2026-09-12-app-window-design.md` (build-order steps 1–3). Plans B–D cover steps 4–7.

## Global Constraints

- Branch `ui/qml-rewrite`. `npm run validate` and `python -m pyflakes companion/*.py` pass at the end of every task.
- Never commit `companion/data/uxp_*.json`, `premiere_shortcut_configuration.log`, `fxpalette.log`, or `.gitattributes`.
- The plugin side is untouched (`index.js`, `execution-adapter.js`, `transport.js`, `manifest.json`); `uxp_execution_adapter.py` loses only its one telemetry call.
- Settings stay in `SETTINGS_FILE` (`%APPDATA%\Adobe\CEP\extensions\EffectPalette\settings.json`).
- QML files sit flat in `companion/qml/` and use `import "."` (the `Theme` singleton comes from the existing `qmldir`).
- Colours, spacing, type and motion come from `Theme.qml` only; every `Behavior`/`Transition` is gated by `Theme.animationsEnabled`.
- Every user-visible string goes through `tr()` / `i18n.t("key") + i18n.retranslate`, with `en` and `pt` entries in `STRINGS`.
- Release builds (`sys.frozen`) write no log file. Existing `Documents\FX.palette_Beta_Report` folders are never touched.
- The old `QtSettingsCenter`, `QtHotkeyCatalogEditor` and `QtAliasTargetPicker` keep working until Plan D.
- Off-host tests prove nothing about Premiere; the host test is requested at the end.
- Commit messages end with `Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>`.

## File Structure

| File | Responsibility |
| --- | --- |
| `companion/app_log.py` (new) | DEV-only error log: `log_exception`, `log_warning`, `LOG_FILE`, `DEV_BUILD`. |
| `companion/beta_report.py` (deleted) | — |
| `companion/window_chrome.py` (new) | `ChromeMetrics`, pure `hit_test()`, `WindowChrome` native filter + DWM setup. |
| `companion/settings_view_models.py` (new) | `SettingsServices` protocol, `GeneralSettingsViewModel`. |
| `companion/qml_host.py` | One engine for both windows; notifying `animationsEnabled`; `load_app_window()`. |
| `companion/qml/AppWindow.qml` (new) | Frame: title bar, rail, section host, `showSection()`. |
| `companion/qml/RailItem.qml`, `AppIcon.qml`, `SectionHeader.qml`, `Card.qml`, `SettingRow.qml`, `Switch.qml`, `Select.qml`, `Keycap.qml` (new) | Shared controls. |
| `companion/qml/GeneralSection.qml` (new) | General section. |
| `companion/qml/Palette.qml` | `Theme.animationsEnabled` bound to the live metric. |
| `companion/app.py` | Beta removal; `AppSettingsServices`; `show_app_window()`; DEV tray item. |
| `companion/uxp_execution_adapter.py` | Telemetry call removed. |
| `companion/tests/run_tests.py`, `.gitignore`, `CLAUDE.md` | Log dir for tests, ignore rule, doc line. |
| `companion/tests/test_app_log.py`, `test_window_chrome.py`, `test_settings_view_models.py`, `test_app_window_qml.py` (new); `test_app.py`, `test_palette_boot.py` | Tests. |

---

### Task 1: `app_log.py` — the DEV-only error log

**Files:**
- Create: `companion/app_log.py`
- Test: `companion/tests/test_app_log.py`
- Modify: `companion/tests/run_tests.py`, `.gitignore`

**Interfaces:**
- Produces: `app_log.log_exception(context: str, exc: BaseException) -> None`, `app_log.log_warning(message: str) -> None`, `app_log.LOG_FILE: Path | None`, `app_log.DEV_BUILD: bool`, `app_log.MAX_LOG_BYTES: int`. `FX_PALETTE_LOG_DIR` overrides the folder.

- [ ] **Step 1: Write the failing test** — `companion/tests/test_app_log.py`:

```python
"""app_log: an error log in the DEV build only; the release build writes nothing."""

from __future__ import annotations

import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path


class AppLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._previous_dir = os.environ.get("FX_PALETTE_LOG_DIR")
        os.environ["FX_PALETTE_LOG_DIR"] = self.tmp.name
        import app_log
        self.log = importlib.reload(app_log)

    def tearDown(self):
        sys.__dict__.pop("frozen", None)
        if self._previous_dir is None:
            os.environ.pop("FX_PALETTE_LOG_DIR", None)
        else:
            os.environ["FX_PALETTE_LOG_DIR"] = self._previous_dir
        importlib.reload(self.log)
        self.tmp.cleanup()

    def _path(self):
        return Path(self.tmp.name) / "fxpalette.log"

    def test_dev_build_writes_the_exception_with_context_and_traceback(self):
        try:
            raise ValueError("boom")
        except ValueError as exc:
            self.log.log_exception("Loading the catalog", exc)
        text = self._path().read_text(encoding="utf-8")
        self.assertIn("[ERROR] Loading the catalog: boom", text)
        self.assertIn("Traceback", text)
        self.assertIn("ValueError", text)

    def test_warning_is_written_with_its_level(self):
        self.log.log_warning("System tray unavailable")
        self.assertIn("[WARN] System tray unavailable", self._path().read_text(encoding="utf-8"))

    def test_log_is_capped_and_keeps_the_newest_lines(self):
        self.log.MAX_LOG_BYTES = 2048
        for index in range(200):
            self.log.log_warning(f"line {index:04d} " + "x" * 40)
        text = self._path().read_text(encoding="utf-8")
        self.assertLessEqual(self._path().stat().st_size, 2048)
        self.assertIn("line 0199", text)
        self.assertNotIn("line 0000", text)

    def test_release_build_writes_nothing(self):
        sys.frozen = True
        self.log = importlib.reload(self.log)
        self.assertFalse(self.log.DEV_BUILD)
        self.assertIsNone(self.log.LOG_FILE)
        self.log.log_warning("must not be written")
        try:
            raise RuntimeError("x")
        except RuntimeError as exc:
            self.log.log_exception("context", exc)
        self.assertFalse(self._path().exists())


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_app_log -v`
Expected: ERROR — `ModuleNotFoundError: No module named 'app_log'`.

- [ ] **Step 3: Write `companion/app_log.py`**

```python
"""The companion's error log -- written in the DEV build only.

Running from source (`python app.py`) appends errors and warnings to
companion/data/fxpalette.log, capped at MAX_LOG_BYTES (the oldest half is dropped when a write
would pass the cap). The installed build (PyInstaller, sys.frozen) writes nothing at all.
FX_PALETTE_LOG_DIR overrides the folder; the off-host tests point it at a temporary directory.
"""

from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

MAX_LOG_BYTES = 256 * 1024
DEV_BUILD = not getattr(sys, "frozen", False)


def _log_dir() -> Path:
    override = os.environ.get("FX_PALETTE_LOG_DIR")
    return Path(override) if override else Path(__file__).resolve().parent / "data"


LOG_FILE: Path | None = _log_dir() / "fxpalette.log" if DEV_BUILD else None


def _append(text: str) -> None:
    if LOG_FILE is None:
        return
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        try:
            size = LOG_FILE.stat().st_size
        except OSError:
            size = 0
        if size + len(text.encode("utf-8")) > MAX_LOG_BYTES:
            with LOG_FILE.open("rb") as source:
                source.seek(max(0, size - MAX_LOG_BYTES // 2))
                tail = source.read()
            newline = tail.find(b"\n")
            LOG_FILE.write_bytes(tail[newline + 1:] if newline >= 0 else b"")
        with LOG_FILE.open("a", encoding="utf-8") as handle:
            handle.write(text)
    except Exception:
        pass  # logging must never take the app down


def _line(level: str, message: str) -> str:
    return f"{datetime.now().astimezone().isoformat(timespec='seconds')} [{level}] {message}\n"


def log_warning(message: str) -> None:
    _append(_line("WARN", message))


def log_exception(context: str, exc: BaseException) -> None:
    """Same signature as the beta_report function it replaces, so call sites don't change."""
    details = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    _append(_line("ERROR", f"{context}: {exc}") + details + "\n")
```

- [ ] **Step 4: Point the test runner at a temporary log folder** — in `companion/tests/run_tests.py` replace

```python
_REPORT_TMP = tempfile.mkdtemp(prefix="fxpalette-tests-")
os.environ.setdefault("FX_PALETTE_REPORT_DIR", _REPORT_TMP)
```

with

```python
_LOG_TMP = tempfile.mkdtemp(prefix="fxpalette-tests-")
os.environ.setdefault("FX_PALETTE_LOG_DIR", _LOG_TMP)
```

and change the comment above it to `# Qt must not need a display, and the tests must never write the user's real log.`

- [ ] **Step 5: Ignore the log** — in `.gitignore`, under the `premiere_shortcut_configuration.log` block, add:

```gitignore

# DEV-build error log written by companion/app_log.py.
companion/data/fxpalette.log
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_app_log -v`
Expected: 4 tests OK.

- [ ] **Step 7: Commit**

```bash
git add companion/app_log.py companion/tests/test_app_log.py companion/tests/run_tests.py .gitignore
git commit -m "feat(log): add a DEV-only error log to replace the beta report"
```

---
### Task 2: Remove the beta tooling and the debug window

**Files:**
- Modify: `companion/app.py`, `companion/uxp_execution_adapter.py`, `CLAUDE.md`
- Delete: `companion/beta_report.py`
- Test: `companion/tests/test_app.py`

**Interfaces:**
- Consumes: `app_log.log_exception`, `app_log.log_warning` (Task 1).
- Produces: `SystemTrayController(palette)`, `HotkeyListener(palette)` (no debug window argument); `QtEffectPalette.show()` / `toggle()` without `invoked_at`; `app.app_log` imported in place of `beta_report`.

- [ ] **Step 1: Write the failing test** — append to `companion/tests/test_app.py`, before `if __name__ == "__main__":`:

```python
class BetaToolingRemovedTests(unittest.TestCase):
    """The debug window and the beta-report tooling are gone; errors go to app_log."""

    def test_beta_report_module_is_gone(self):
        import importlib.util
        self.assertIsNone(importlib.util.find_spec("beta_report"))

    def test_debug_window_and_beta_prompts_are_gone(self):
        for name in ("QtDebugWindow", "create_debug_window", "ENABLE_DEBUG_HOTKEY",
                     "BETA_FEEDBACK_MIN_OPEN_SECONDS", "PREMIERE_MONITOR_INTERVAL_MS"):
            self.assertFalse(hasattr(app, name), name)
        for name in ("_start_premiere_monitor", "_monitor_premiere_shutdown",
                     "_show_beta_feedback_dialog", "show_message"):
            self.assertFalse(hasattr(app.QtEffectPalette, name), name)
        for key in ("tray_debug_window", "tray_generate_beta_report", "tray_open_report_folder"):
            self.assertNotIn(key, app.STRINGS)

    def test_tray_and_hotkeys_no_longer_take_a_debug_window(self):
        import inspect
        self.assertEqual(list(inspect.signature(app.SystemTrayController).parameters), ["palette"])
        self.assertEqual(list(inspect.signature(app.HotkeyListener).parameters), ["palette"])

    def test_errors_go_to_app_log(self):
        import app_log
        self.assertIs(app.app_log, app_log)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_app.BetaToolingRemovedTests -v`
Expected: 4 failures/errors (module still found, names still present, signatures still take `debug`, no `app.app_log`).

- [ ] **Step 3: Remove every telemetry call with a syntax-tree script** — save as `%TEMP%\strip_beta.py` (outside the repo; it is a one-off) and run `python "%TEMP%\strip_beta.py" companion`:

```python
"""One-off migration: remove every beta_report.write_event(...) statement and move the logging
calls to app_log. A block left with nothing in it gets a single `pass`."""
import ast
import sys
from pathlib import Path


def is_event(stmt):
    return (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)
            and ast.unparse(stmt.value.func) == "beta_report.write_event")


def strip_events(path):
    raw = path.read_bytes().decode("utf-8")
    eol = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n")
    lines = text.split("\n")
    edits = []
    for node in ast.walk(ast.parse(text)):
        for field in ("body", "orelse", "finalbody"):
            block = getattr(node, field, None)
            if not isinstance(block, list) or not block or not isinstance(block[0], ast.stmt):
                continue
            events = [s for s in block if is_event(s)]
            emptied = bool(events) and len(events) == len(block)
            for index, stmt in enumerate(events):
                edits.append((stmt.lineno, stmt.end_lineno, stmt.col_offset, emptied and index == 0))
    for start, end, indent, keep_pass in sorted(edits, reverse=True):
        lines[start - 1:end] = [" " * indent + "pass"] if keep_pass else []
    path.write_bytes("\n".join(lines).replace("\n", eol).encode("utf-8"))
    return len(edits)


def replace_once(path, old, new):
    raw = path.read_bytes().decode("utf-8")
    eol = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n")
    assert text.count(old) == 1, (path.name, text.count(old), old[:70])
    path.write_bytes(text.replace(old, new).replace("\n", eol).encode("utf-8"))


folder = Path(sys.argv[1])
app, adapter = folder / "app.py", folder / "uxp_execution_adapter.py"
print("events removed from app.py:", strip_events(app))
print("events removed from uxp_execution_adapter.py:", strip_events(adapter))
replace_once(app, "import beta_report\n", "import app_log\n")
replace_once(app, "    beta_report.start_session(APP_DIR, DATA_DIR)\n\n", "")
replace_once(app, 'beta_report.log_app("System tray unavailable: pystray/Pillow not installed", "WARN")',
             'app_log.log_warning("System tray unavailable: pystray/Pillow not installed")')
raw = app.read_bytes().decode("utf-8")
print("log_exception calls moved to app_log:", raw.count("beta_report.log_exception("))
app.write_bytes(raw.replace("beta_report.log_exception(", "app_log.log_exception(").encode("utf-8"))
replace_once(adapter, "import beta_report\n", "")
```

Expected output: `events removed from app.py: 45`, `... uxp_execution_adapter.py: 1`, `log_exception calls moved to app_log: 19`. (Verified on a copy on 2026-09-12.)

- [ ] **Step 4: Delete the beta-only code in `companion/app.py`** — each edit is an exact old → new replacement.

a. `STRINGS`: delete these three lines:

```python
    "tray_debug_window": {"en": "Debug window", "pt": "Janela de debug"},
    "tray_generate_beta_report": {"en": "Generate beta report", "pt": "Gerar relatorio beta"},
    "tray_open_report_folder": {"en": "Open reports folder", "pt": "Abrir pasta de relatorios"},
```

b. Constants: delete

```python
ENABLE_DEBUG_HOTKEY = os.environ.get("EFFECT_PALETTE_ENABLE_DEBUG_HOTKEY", "").lower() in {"1", "true", "yes", "on"}
BETA_FEEDBACK_MIN_OPEN_SECONDS = int(os.environ.get(
    "EFFECT_PALETTE_BETA_FEEDBACK_MIN_OPEN_SECONDS",
    os.environ.get("EFFECT_PALETTE_BETA_FEEDBACK_SECONDS", "300"),
))
PREMIERE_MONITOR_INTERVAL_MS = 30000
```

c. `premiere_is_running`: replace the docstring `"""Best-effort check used only for closed beta feedback prompts."""` with `"""Best-effort check that Premiere is running (used by Diagnostics)."""`.

d. `QtEffectPalette.__init__`: delete the lines `self._premiere_monitor_job = None`, `self._premiere_seen = False`, `self._premiere_seen_since = None`, `self._feedback_prompt_shown = False`, `self._open_requested_at = None` and `self._start_premiere_monitor()`.

e. Delete the three methods from `    def _start_premiere_monitor(self):` down to (not including) `    def _anchor_window_to_pointer(self):` — `_start_premiere_monitor`, `_monitor_premiere_shutdown`, `_show_beta_feedback_dialog`.

f. `shutdown()`: delete the line `            "_premiere_monitor_job",` from the job-name tuple.

g. Delete the method `show_message` (from `    def show_message(self, title: str, text: str, *, error: bool = False):` through `        box.exec()` and the blank line after it).

h. Delete `class QtDebugWindow:` entirely (up to, not including, `class SystemTrayController:`), and delete

```python
def create_debug_window(palette) -> QtDebugWindow:
    return QtDebugWindow(palette)


```

i. `SystemTrayController`:
   - `def __init__(self, palette: "QtEffectPalette", debug: QtDebugWindow):` → `def __init__(self, palette: "QtEffectPalette"):`, and delete `        self.debug = debug`.
   - Delete the methods `_show_debug`, `_generate_beta_report` and `_open_report_folder`.
   - In `start()`, delete the menu lines `pystray.MenuItem(lambda item: tr("tray_debug_window"), self._show_debug),`, `pystray.MenuItem(lambda item: tr("tray_generate_beta_report"), self._generate_beta_report),`, `pystray.MenuItem(lambda item: tr("tray_open_report_folder"), self._open_report_folder),` and the `pystray.Menu.SEPARATOR,` directly above the two beta items (so exactly one separator remains before "Quit").

j. `HotkeyListener`:
   - `def __init__(self, palette: "QtEffectPalette", debug: QtDebugWindow):` → `def __init__(self, palette: "QtEffectPalette"):`, and delete `        self.debug = debug`.
   - In `_build_specs`, delete the whole `if ENABLE_DEBUG_HOTKEY:` block (the inserted `toggle_debug` `HotkeySpec`).
   - In `_dispatch_hotkey`, delete

```python
        elif spec.callback_name == "toggle_debug":
            self.debug.toggle()
```

   - In the pynput fallback bindings, delete

```python
        if ENABLE_DEBUG_HOTKEY and 2 in self._specs_by_id:
            bindings["<ctrl>+d"] = lambda: self._schedule_dispatch(self._specs_by_id[2])
```

   - If `grep -n "VK_D\b" companion/app.py` now shows only its definition, delete that definition line.

k. `main()`: delete `    print(f"  Debug      : {'Ctrl+D' if ENABLE_DEBUG_HOTKEY else 'menu da system tray'}")` and `    debug   = create_debug_window(palette)`; change

```python
    tray    = SystemTrayController(palette, debug)
    hotkey  = HotkeyListener(palette, debug)
```

to

```python
    tray    = SystemTrayController(palette)
    hotkey  = HotkeyListener(palette)
```

l. Values that only fed a removed event (pyflakes lists them after Step 3):
   - `_complete_apply`: delete

```python
        elapsed_ms = None
        if self._apply_started_at is not None:
            elapsed_ms = round((time.perf_counter() - self._apply_started_at) * 1000.0, 2)
```

   - The apply-timeout branch: delete `                effect_name = self.apply_controller.activeEffect.get("name", "")`.
   - `_dispatch_apply`: delete its first line `        name = effect.get("name", "")`.
   - The Label `dispatch()`: `                sent = send_native_shortcut(shortcut)` (the one directly followed by `            dispatch_when_window_foreground(self, premiere_hwnd, dispatch, action="set_label")`) → `                send_native_shortcut(shortcut)`.
   - `_report_focus_acquired`: delete

```python
        elapsed_ms = None
        if self._open_requested_at is not None:
            elapsed_ms = round((time.perf_counter() - self._open_requested_at) * 1000.0, 2)
        if self._open_requested_at is not None:
            pass
```

   - `HotkeyListener._dispatch_hotkey`: `                executed = execute_configured_hotkey_action(self.palette, spec.action)` → `                execute_configured_hotkey_action(self.palette, spec.action)`.

m. The open-latency timestamp is dead now; remove its plumbing:
   - `    def show(self, invoked_at: float | None = None):` → `    def show(self):`, and delete `        self._open_requested_at = invoked_at or time.perf_counter()`.
   - `toggle`:

```python
    def toggle(self, invoked_at: float | None = None):
        self.hide() if self.is_open else self.show(invoked_at=invoked_at)
```

  → 

```python
    def toggle(self):
        self.hide() if self.is_open else self.show()
```

   - `_dispatch_hotkey`: signature → `def _dispatch_hotkey(self, spec: HotkeySpec, *, focus_verified: bool = False):`, and

```python
            try:
                self.palette.toggle(invoked_at=triggered_at)
            except TypeError:
                self.palette.toggle()
```

  → `            self.palette.toggle()`.
   - `_schedule_dispatch`: delete `                triggered_at = time.perf_counter()` and change the lambda to

```python
                callback = lambda spec=spec, checked=native_focus_checked: self._dispatch_hotkey(
                    spec,
                    focus_verified=checked,
                )
```

n. The shortcut editor's reserved-combination label: `parse_hotkey_shortcut("Ctrl+Q"): self._text("atalho de depuração", "debug shortcut"),` → `parse_hotkey_shortcut("Ctrl+Q"): self._text("atalho de encerrar", "quit shortcut"),` (Ctrl+Q is the quit shortcut).

- [ ] **Step 5: `companion/uxp_execution_adapter.py`** — delete the comment and the variable that fed the removed event:

```python
        # stdout alone is invisible in the installed (windowed) build, so a plugin-side failure
        # left no trace anywhere - the palette's own telemetry only records that it gave up
        # waiting. Record the plugin's real verdict, and how long it actually took, so a request
        # that outlives REQUEST_TIMEOUT_SECONDS is still diagnosable after the fact.
        sent_at = entry.get("sent_at")
```

- [ ] **Step 6: Delete the module and update the doc line**

```bash
git rm companion/beta_report.py
```

In `CLAUDE.md`, replace the bullet that starts `` - `beta_report.py` writes local-only logs/telemetry`` with:

```markdown
- `app_log.py` writes an error log in the DEV build only (`companion/data/fxpalette.log`,
  capped at 256 KB); the installed build writes nothing (`FX_PALETTE_LOG_DIR` overrides the
  folder; the tests point it at a temp folder).
```

- [ ] **Step 7: Verify nothing is left behind**

Run: `grep -rn "beta_report\|write_event\|QtDebugWindow\|ENABLE_DEBUG_HOTKEY\|_open_requested_at\|invoked_at\|triggered_at" companion/*.py`
Expected: no output.

Run: `python -m pyflakes companion/*.py`
Expected: no output.

- [ ] **Step 8: Run the tests**

Run: `npm run validate`
Expected: PASS, including `BetaToolingRemovedTests` (4 tests).

- [ ] **Step 9: Commit**

```bash
git add -A companion/app.py companion/uxp_execution_adapter.py companion/tests/test_app.py CLAUDE.md
git commit -m "refactor: remove the debug window and the beta-report tooling"
```

---
### Task 3: `window_chrome.py` — our title bar on a real Windows window

**Files:**
- Create: `companion/window_chrome.py`
- Test: `companion/tests/test_window_chrome.py`

**Interfaces:**
- Produces: `ChromeMetrics(title_height: int, button_width: int, resize_border: int = 8)`; `hit_test(x, y, width, height, *, dpr, maximized, metrics) -> int` (returns `HTCLIENT`, `HTCAPTION`, `HTMAXBUTTON`, or one of `HTLEFT`…`HTBOTTOMRIGHT`); `WindowChrome(window, metrics)` with `attach() -> bool`, `detach()`, `attached: bool`. While the pointer is over the maximise button, `WindowChrome` sets the window property `maxButtonHovered` (bool).

- [ ] **Step 1: Write the failing test** — `companion/tests/test_window_chrome.py`:

```python
"""window_chrome: the hit-test geometry is pure and tested here; the Win32 glue is host-tested."""

from __future__ import annotations

import unittest

import window_chrome as chrome

METRICS = chrome.ChromeMetrics(title_height=40, button_width=46)
W, H = 1000, 600


def hit(x, y, *, maximized=False, dpr=1.0, width=W, height=H):
    return chrome.hit_test(x, y, width, height, dpr=dpr, maximized=maximized, metrics=METRICS)


class HitTestTests(unittest.TestCase):
    def test_edges_and_corners_resize(self):
        cases = {
            (2, 300): chrome.HTLEFT, (W - 3, 300): chrome.HTRIGHT,
            (500, 2): chrome.HTTOP, (500, H - 3): chrome.HTBOTTOM,
            (2, 2): chrome.HTTOPLEFT, (W - 3, 2): chrome.HTTOPRIGHT,
            (2, H - 3): chrome.HTBOTTOMLEFT, (W - 3, H - 3): chrome.HTBOTTOMRIGHT,
        }
        for (x, y), expected in cases.items():
            self.assertEqual(hit(x, y), expected, (x, y))

    def test_the_free_title_bar_is_the_caption(self):
        self.assertEqual(hit(60, 20), chrome.HTCAPTION)
        self.assertEqual(hit(500, 20), chrome.HTCAPTION)

    def test_the_maximise_button_is_the_native_maximise_button(self):
        # Buttons, right-aligned: minimise, maximise, close, 46 px each.
        self.assertEqual(hit(W - 46 - 23, 20), chrome.HTMAXBUTTON)

    def test_minimise_and_close_are_left_to_qml(self):
        self.assertEqual(hit(W - 23, 20), chrome.HTCLIENT)
        self.assertEqual(hit(W - 2 * 46 - 23, 20), chrome.HTCLIENT)

    def test_the_content_is_client(self):
        self.assertEqual(hit(500, 300), chrome.HTCLIENT)
        self.assertEqual(hit(500, 40), chrome.HTCLIENT)  # first row below the bar

    def test_maximised_has_no_resize_edges(self):
        self.assertEqual(hit(2, 300, maximized=True), chrome.HTCLIENT)
        self.assertEqual(hit(500, 2, maximized=True), chrome.HTCAPTION)

    def test_geometry_scales_with_the_display(self):
        # At 150 % the 40 px bar is 60 physical px and each button 69.
        width = 1500
        self.assertEqual(hit(750, 50, dpr=1.5, width=width), chrome.HTCAPTION)
        self.assertEqual(hit(750, 70, dpr=1.5, width=width), chrome.HTCLIENT)
        self.assertEqual(hit(width - 69 - 30, 30, dpr=1.5, width=width), chrome.HTMAXBUTTON)


class WindowChromeTests(unittest.TestCase):
    def test_attach_is_harmless_where_there_is_no_real_window(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtGui
        app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
        window = QtGui.QWindow()
        window.resize(400, 300)
        window.show()
        bound = chrome.WindowChrome(window, METRICS)
        self.assertIsInstance(bound.attach(), bool)
        bound.detach()
        self.assertFalse(bound.attached)
        window.close()
        del app


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_window_chrome -v`
Expected: ERROR — `ModuleNotFoundError: No module named 'window_chrome'`.

- [ ] **Step 3: Write `companion/window_chrome.py`**

```python
"""Our own title bar on a real Windows window.

The window stays a normal WS_OVERLAPPEDWINDOW, so the taskbar button, resizing, Aero snap,
the Windows 11 snap-layouts flyout, the DWM shadow and the rounded corners all stay native.
A native event filter makes the whole window client area and answers Windows' hit-test
questions from the title-bar geometry QML owns. Verified in a spike on 2026-09-12 (see
docs/superpowers/specs/2026-09-12-app-window-design.md); only hit_test() is unit-tested here,
the Win32 glue is host-tested.
"""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass

from PySide6 import QtCore

HTCLIENT, HTCAPTION, HTMAXBUTTON = 1, 2, 9
HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = range(10, 18)

WM_NCCALCSIZE, WM_NCHITTEST = 0x0083, 0x0084
WM_NCMOUSEMOVE, WM_NCLBUTTONDOWN, WM_NCLBUTTONUP, WM_NCMOUSELEAVE = 0x00A0, 0x00A1, 0x00A2, 0x02A2
SM_CXFRAME, SM_CXPADDEDBORDER = 32, 92
DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND = 20, 33, 2
SWP_FRAMECHANGED_ONLY = 0x0027  # NOSIZE | NOMOVE | NOZORDER | FRAMECHANGED


@dataclass(frozen=True)
class ChromeMetrics:
    title_height: int       # logical px
    button_width: int       # logical px; minimise, maximise, close, right-aligned in that order
    resize_border: int = 8  # physical px


def hit_test(x: float, y: float, width: float, height: float, *, dpr: float, maximized: bool,
             metrics: ChromeMetrics) -> int:
    """What (x, y) is, in physical px from the client area's top-left corner.

    width/height are the client area's physical size. Normal windows are all client area, so
    this is also window-relative; maximised, the client is inset by the off-screen frame and
    there are no resize edges.
    """
    if not maximized:
        border = metrics.resize_border
        left, right = x < border, x >= width - border
        top, bottom = y < border, y >= height - border
        if top and left:
            return HTTOPLEFT
        if top and right:
            return HTTOPRIGHT
        if bottom and left:
            return HTBOTTOMLEFT
        if bottom and right:
            return HTBOTTOMRIGHT
        if left:
            return HTLEFT
        if right:
            return HTRIGHT
        if top:
            return HTTOP
        if bottom:
            return HTBOTTOM
    lx, ly, logical_width = x / dpr, y / dpr, width / dpr
    if 0 <= ly < metrics.title_height:
        max_left = logical_width - 2 * metrics.button_width
        if max_left <= lx < max_left + metrics.button_width:
            return HTMAXBUTTON
        if lx >= logical_width - 3 * metrics.button_width:
            return HTCLIENT  # minimise and close: QML handles those clicks
        return HTCAPTION
    return HTCLIENT


class WindowChrome(QtCore.QAbstractNativeEventFilter):
    """Binds one QWindow. attach() after the window's first show(); a no-op off Windows."""

    def __init__(self, window, metrics: ChromeMetrics):
        super().__init__()
        self._window = window
        self._metrics = metrics
        self._hwnd = 0
        self._user32 = None

    @property
    def attached(self) -> bool:
        return bool(self._hwnd)

    def attach(self) -> bool:
        if sys.platform != "win32" or self._hwnd:
            return bool(self._hwnd)
        from ctypes import wintypes
        try:
            self._user32 = ctypes.WinDLL("user32")
            dwmapi = ctypes.WinDLL("dwmapi")
        except OSError:
            return False
        app = QtCore.QCoreApplication.instance()
        if app is None:
            return False
        app.installNativeEventFilter(self)
        self._hwnd = int(self._window.winId())
        hwnd = wintypes.HWND(self._hwnd)

        def dwm_set(attribute: int, value: int) -> None:
            data = ctypes.c_int(value)
            dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data))

        class MARGINS(ctypes.Structure):
            _fields_ = [("left", ctypes.c_int), ("right", ctypes.c_int),
                        ("top", ctypes.c_int), ("bottom", ctypes.c_int)]

        dwm_set(DWMWA_USE_IMMERSIVE_DARK_MODE, 1)  # dark system menu and snap flyouts
        dwm_set(DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)
        dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(MARGINS(0, 0, 1, 0)))  # shadow
        size = self._window.size()
        self._user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_FRAMECHANGED_ONLY)
        self._window.resize(size)  # Qt reserved room for a frame that no longer exists
        return True

    def detach(self) -> None:
        app = QtCore.QCoreApplication.instance()
        if app is not None and self._hwnd:
            app.removeNativeEventFilter(self)
        self._hwnd = 0

    def _maximized(self) -> bool:
        from ctypes import wintypes
        return bool(self._user32.IsZoomed(wintypes.HWND(self._hwnd)))

    def nativeEventFilter(self, event_type, message):
        if not self._hwnd or bytes(event_type) != b"windows_generic_MSG":
            return False, 0
        from ctypes import wintypes
        msg = wintypes.MSG.from_address(int(message))
        if msg.hWnd != self._hwnd:
            return False, 0
        if msg.message == WM_NCCALCSIZE and msg.wParam:
            if self._maximized():
                self._inset_maximized_client(msg.lParam)
            return True, 0
        if msg.message == WM_NCHITTEST:
            return True, self._hit(ctypes.c_short(msg.lParam & 0xFFFF).value,
                                   ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value)
        if msg.message == WM_NCMOUSEMOVE:
            self._window.setProperty("maxButtonHovered", msg.wParam == HTMAXBUTTON)
        elif msg.message == WM_NCMOUSELEAVE:
            self._window.setProperty("maxButtonHovered", False)
        elif msg.message == WM_NCLBUTTONDOWN and msg.wParam == HTMAXBUTTON:
            return True, 0
        elif msg.message == WM_NCLBUTTONUP and msg.wParam == HTMAXBUTTON:
            if self._maximized():
                self._window.showNormal()
            else:
                self._window.showMaximized()
            return True, 0
        return False, 0

    def _inset_maximized_client(self, lparam: int) -> None:
        from ctypes import wintypes

        class NCCALCSIZE_PARAMS(ctypes.Structure):
            _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]

        params = NCCALCSIZE_PARAMS.from_address(lparam)
        dpi = self._user32.GetDpiForWindow(wintypes.HWND(self._hwnd))
        frame = (self._user32.GetSystemMetricsForDpi(SM_CXFRAME, dpi)
                 + self._user32.GetSystemMetricsForDpi(SM_CXPADDEDBORDER, dpi))
        rect = params.rgrc[0]
        rect.left += frame
        rect.right -= frame
        rect.top += frame
        rect.bottom -= frame

    def _hit(self, screen_x: int, screen_y: int) -> int:
        from ctypes import wintypes
        origin = wintypes.POINT(0, 0)
        self._user32.ClientToScreen(wintypes.HWND(self._hwnd), ctypes.byref(origin))
        client = wintypes.RECT()
        self._user32.GetClientRect(wintypes.HWND(self._hwnd), ctypes.byref(client))
        return hit_test(screen_x - origin.x, screen_y - origin.y, client.right, client.bottom,
                        dpr=self._window.devicePixelRatio(), maximized=self._maximized(),
                        metrics=self._metrics)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_window_chrome -v`
Expected: 8 tests OK.

- [ ] **Step 5: Full suite and lint**

Run: `python -m pyflakes companion/*.py && npm run validate`
Expected: clean, PASS.

- [ ] **Step 6: Commit**

```bash
git add companion/window_chrome.py companion/tests/test_window_chrome.py
git commit -m "feat(window): add window_chrome for a custom title bar on a real Windows window"
```

---
### Task 4: The app window shell (title bar, rail, section pages)

**Files:**
- Create: `companion/qml/AppWindow.qml`, `companion/qml/AppLogo.qml`, `companion/qml/TitleButton.qml`, `companion/qml/AppIcon.qml`, `companion/qml/RailItem.qml`, `companion/qml/SectionHeader.qml`, `companion/qml/SectionPage.qml`
- Modify: `companion/qml_host.py`, `companion/app.py`
- Test: `companion/tests/test_app_window_qml.py`, `companion/tests/test_palette_boot.py`

**Interfaces:**
- Consumes: `window_chrome.WindowChrome`, `window_chrome.ChromeMetrics` (Task 3).
- Produces:
  - `QmlPaletteHost.load_app_window(context: dict[str, QtCore.QObject] | None = None) -> QQuickWindow` (second root in the palette's engine).
  - `AppWindow.qml` root (`objectName: "appWindow"`): properties `section: string`, `sections: var` (`["general", "shortcuts", "aliases", "diagnostics"]`), `chromeTitleHeight: int` (40), `chromeButtonWidth: int` (46), `maxButtonHovered: bool`; function `showSection(name)`; one page per section with `objectName: "page_<name>"`; rail items `objectName: "rail_<name>"`. Closing only hides it.
  - `SectionPage.qml`: `title`, `description`, default property `content` (a column).
  - `QtEffectPalette.show_app_window(section: str = "general")`, `QtEffectPalette.app_window` (None until first open), `QtEffectPalette._app_window_context() -> dict`.
  - STRINGS keys: `app_window_title`, `section_general`, `section_shortcuts`, `section_aliases`, `section_diagnostics`, `section_general_desc`, `section_shortcuts_desc`, `section_aliases_desc`, `section_diagnostics_desc`, `section_coming_soon`, `tray_app_window_preview`.

- [ ] **Step 1: Write the failing QML test** — `companion/tests/test_app_window_qml.py`:

```python
"""The app window's QML, loaded into the palette's engine, offscreen. Proves bindings and
structure, nothing about Premiere or about how the native frame behaves."""

from __future__ import annotations

import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtWidgets

from palette_view_models import ApplyController, PaletteViewModel
from qml_host import QmlPaletteHost
from test_view_models import CATALOG, FakeAdapter, FakeQueryServices, FakeScheduler


def qt_app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class AppWindowShellTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        services = FakeQueryServices(CATALOG)
        self.host = QmlPaletteHost(PaletteViewModel(services), ApplyController(FakeAdapter(), FakeScheduler()),
                                   services.translate, animations_enabled=False)
        self.host.load()
        self.window = self.host.load_app_window(self.context())
        self.window.show()
        self._settle()

    def context(self):
        return {}

    def tearDown(self):
        self.host.shutdown()

    def _settle(self, seconds=0.2):
        end = time.time() + seconds
        while time.time() < end:
            self.app.processEvents()
            time.sleep(0.005)

    def _find(self, name):
        def walk(item):
            for child in item.childItems():
                if child.objectName() == name:
                    return child
                found = walk(child)
                if found is not None:
                    return found
            return None
        return walk(self.window.contentItem())

    def test_loads_without_warnings_next_to_the_palette(self):
        self.assertEqual(self.host.warnings, [])
        self.assertIsNot(self.window, self.host.window)
        self.assertEqual(self.window.objectName(), "appWindow")

    def test_is_a_normal_window_not_a_tool_or_always_on_top(self):
        flags = self.window.flags()
        self.assertFalse(flags & QtCore.Qt.WindowType.Tool == QtCore.Qt.WindowType.Tool)
        self.assertFalse(flags & QtCore.Qt.WindowType.WindowStaysOnTopHint)

    def test_publishes_the_title_bar_geometry_for_the_native_chrome(self):
        self.assertEqual(self.window.property("chromeTitleHeight"), 40)
        self.assertEqual(self.window.property("chromeButtonWidth"), 46)
        self.assertEqual(self._find("titleBar").height(), 40)

    def test_rail_has_one_item_per_section(self):
        for name in ("general", "shortcuts", "aliases", "diagnostics"):
            self.assertIsNotNone(self._find(f"rail_{name}"), name)

    def test_show_section_switches_the_visible_page(self):
        self.assertEqual(self.window.property("section"), "general")
        self.window.showSection("aliases")
        self._settle(0.05)
        self.assertEqual(self.window.property("section"), "aliases")
        self.assertTrue(self._find("page_aliases").isVisible())
        self.assertFalse(self._find("page_general").isVisible())

    def test_unknown_section_is_ignored(self):
        self.window.showSection("nope")
        self.assertEqual(self.window.property("section"), "general")

    def test_closing_only_hides_it(self):
        self.window.close()
        self._settle(0.05)
        self.assertFalse(self.window.isVisible())
        self.assertIn(self.window, self.host.engine.rootObjects())
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_app_window_qml -v`
Expected: ERROR — `AttributeError: 'QmlPaletteHost' object has no attribute 'load_app_window'`.

- [ ] **Step 3: Add `load_app_window` to `companion/qml_host.py`** — add this method to `QmlPaletteHost`, after `retranslate`:

```python
    def load_app_window(self, context: dict | None = None):
        """Load AppWindow.qml into the palette's engine: one engine, one Theme, one i18n.

        Context properties (the section view-models) must exist before the load, or the
        first binding pass reports them undefined.
        """
        if self.engine is None:
            raise RuntimeError("load() the palette before the app window")
        root_context = self.engine.rootContext()
        for name, value in (context or {}).items():
            root_context.setContextProperty(name, value)
        before = len(self.engine.rootObjects())
        self.engine.load(QtCore.QUrl.fromLocalFile(str(QML_DIR / "AppWindow.qml")))
        roots = self.engine.rootObjects()
        if len(roots) == before:
            raise RuntimeError(f"AppWindow.qml failed to load: {self.warnings}")
        return roots[-1]
```

- [ ] **Step 4: Create the shared pieces**

`companion/qml/AppLogo.qml`:

```qml
import QtQuick
import "."

// The product mark: the palette's own prompt glyph on the indigo-to-violet tile.
Rectangle {
    width: 20; height: 20; radius: 6
    gradient: Gradient {
        GradientStop { position: 0; color: "#6A6FF0" }
        GradientStop { position: 1; color: "#9B6BF0" }
    }
    Text {
        anchors.centerIn: parent
        text: ">_"; color: "white"
        font.family: Theme.fontFamily; font.pixelSize: 9; font.bold: true
    }
}
```

`companion/qml/AppIcon.qml`:

```qml
import QtQuick
import "."

// Line icons for the app window's sections, drawn in place (no icon font or asset).
Canvas {
    id: icon
    property string kind: "general"
    property color tint: Theme.textMuted
    width: 18; height: 18
    onTintChanged: requestPaint()
    onKindChanged: requestPaint()
    onPaint: {
        const c = getContext("2d")
        c.reset()
        c.strokeStyle = "" + tint
        c.fillStyle = "" + tint
        c.lineWidth = 1.6; c.lineCap = "round"; c.lineJoin = "round"
        if (kind === "general") {
            const knobs = [6, 12, 8]
            for (let i = 0; i < 3; ++i) {
                const y = 4 + i * 5
                c.beginPath(); c.moveTo(2, y); c.lineTo(16, y); c.stroke()
                c.beginPath(); c.arc(knobs[i], y, 2.1, 0, Math.PI * 2); c.fill()
            }
        } else if (kind === "shortcuts") {
            c.strokeRect(1.8, 4.5, 14.4, 9.5)
            for (let i = 0; i < 4; ++i) c.fillRect(4 + i * 3, 7, 1.6, 1.6)
            c.beginPath(); c.moveTo(6, 11.5); c.lineTo(12, 11.5); c.stroke()
        } else if (kind === "aliases") {
            c.beginPath(); c.moveTo(2.5, 9); c.lineTo(8, 3.5); c.lineTo(15.5, 3.5)
            c.lineTo(15.5, 14.5); c.lineTo(8, 14.5); c.closePath(); c.stroke()
            c.beginPath(); c.arc(11.5, 9, 1.5, 0, Math.PI * 2); c.fill()
        } else {
            c.beginPath(); c.moveTo(1.5, 9.5); c.lineTo(5, 9.5); c.lineTo(7, 4)
            c.lineTo(10.5, 15); c.lineTo(12.5, 9.5); c.lineTo(16.5, 9.5); c.stroke()
        }
    }
}
```

`companion/qml/RailItem.qml`:

```qml
import QtQuick
import "."

// One section in the rail: its icon with the name underneath, so no hover is needed.
Rectangle {
    id: item
    property string kind
    property string label
    property bool active: false
    signal clicked()

    width: 64; height: 54; radius: Theme.radiusSm + 2
    color: active ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.16)
         : area.containsMouse ? Theme.surfaceOverlay : "transparent"

    Behavior on color {
        enabled: Theme.animationsEnabled
        ColorAnimation { duration: Theme.durFast }
    }

    AppIcon {
        kind: item.kind
        tint: item.active ? "#B9BCFA" : Theme.textMuted
        anchors.horizontalCenter: parent.horizontalCenter
        y: 9
    }
    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 31
        text: item.label
        color: item.active ? Theme.text : Theme.textMuted
        font.family: Theme.fontFamily; font.pixelSize: 10; font.weight: Font.Medium
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: item.clicked()
    }
}
```

`companion/qml/TitleButton.qml`:

```qml
import QtQuick
import "."

// Minimise / maximise / close. The maximise button's clicks and hover arrive through
// window_chrome on Windows (it reports that area as the native maximise button, which is
// what brings up the snap-layouts flyout); the MouseArea covers every other platform.
Rectangle {
    id: button
    property string glyph: "close"      // min | max | restore | close
    property bool danger: false
    property bool externalHover: false
    signal clicked()

    width: 46; height: parent ? parent.height : 40
    readonly property bool hot: area.containsMouse || externalHover
    color: hot ? (danger ? "#C42B1C" : Theme.surfaceOverlay) : "transparent"

    Behavior on color {
        enabled: Theme.animationsEnabled
        ColorAnimation { duration: Theme.durFast }
    }

    Canvas {
        id: mark
        anchors.centerIn: parent
        width: 10; height: 10
        property color tint: button.hot && button.danger ? "white" : Theme.textMuted
        onTintChanged: requestPaint()
        Connections { target: button; function onGlyphChanged() { mark.requestPaint() } }
        onPaint: {
            const c = getContext("2d")
            c.reset()
            c.strokeStyle = "" + tint
            c.lineWidth = 1
            if (button.glyph === "min") {
                c.beginPath(); c.moveTo(0, 5.5); c.lineTo(10, 5.5); c.stroke()
            } else if (button.glyph === "max") {
                c.strokeRect(0.5, 0.5, 9, 9)
            } else if (button.glyph === "restore") {
                c.strokeRect(0.5, 2.5, 7, 7)
                c.beginPath(); c.moveTo(2.5, 2.5); c.lineTo(2.5, 0.5); c.lineTo(9.5, 0.5)
                c.lineTo(9.5, 7.5); c.lineTo(7.5, 7.5); c.stroke()
            } else {
                c.beginPath(); c.moveTo(0.5, 0.5); c.lineTo(9.5, 9.5)
                c.moveTo(9.5, 0.5); c.lineTo(0.5, 9.5); c.stroke()
            }
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        onClicked: button.clicked()
    }
}
```

`companion/qml/SectionHeader.qml`:

```qml
import QtQuick
import "."

Column {
    property string title
    property string description
    spacing: Theme.spaceXs
    Text {
        text: parent.title
        color: Theme.text
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeDisplay; font.bold: true
    }
    Text {
        width: parent.width
        text: parent.description
        color: Theme.textMuted
        wrapMode: Text.WordWrap
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
    }
}
```

`companion/qml/SectionPage.qml`:

```qml
import QtQuick
import "."

// One section: its header, then its content in a column, scrolling when it is taller than
// the window.
Flickable {
    id: page
    property string title
    property string description
    default property alias content: body.data

    clip: true
    contentWidth: width
    contentHeight: column.implicitHeight + 2 * Theme.spaceXl
    boundsBehavior: Flickable.StopAtBounds

    Column {
        id: column
        x: Theme.spaceXl + Theme.spaceMd
        y: Theme.spaceXl
        width: page.width - 2 * x
        spacing: Theme.spaceLg
        SectionHeader { width: parent.width; title: page.title; description: page.description }
        Column { id: body; width: parent.width; spacing: Theme.spaceLg }
    }
}
```

- [ ] **Step 5: Create `companion/qml/AppWindow.qml`**

```qml
import QtQuick
import "."

// The FX.palette app window: our own title bar (window_chrome keeps it a real Windows
// window), a labelled rail, and one page per section.
Window {
    id: win
    objectName: "appWindow"
    width: 920; height: 620
    minimumWidth: 760; minimumHeight: 520
    visible: false
    color: Theme.surface
    title: "FX.palette"

    // Published for window_chrome.hit_test, in logical px.
    readonly property int chromeTitleHeight: 40
    readonly property int chromeButtonWidth: 46
    property bool maxButtonHovered: false

    readonly property var sections: ["general", "shortcuts", "aliases", "diagnostics"]
    property string section: "general"
    function showSection(name) {
        if (sections.indexOf(name) >= 0)
            section = name
    }

    // Closing keeps the window, and what you were doing in it, alive; it is only hidden.
    onClosing: (close) => { close.accepted = false; win.hide() }

    Rectangle {
        id: titleBar
        objectName: "titleBar"
        width: parent.width; height: win.chromeTitleHeight
        color: Theme.surfaceRaised
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }

        Row {
            x: Theme.spaceLg + 2
            anchors.verticalCenter: parent.verticalCenter
            spacing: 9
            AppLogo { anchors.verticalCenter: parent.verticalCenter }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "FX.palette"; color: Theme.text
                font.family: Theme.fontFamily; font.pixelSize: 13; font.bold: true
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: i18n.t("app_window_title") + i18n.retranslate
                color: Theme.textFaint
                font.family: Theme.fontFamily; font.pixelSize: 13
            }
        }

        Row {
            anchors.right: parent.right
            height: parent.height
            TitleButton { objectName: "minimizeButton"; glyph: "min"; onClicked: win.showMinimized() }
            TitleButton {
                objectName: "maximizeButton"
                glyph: win.visibility === Window.Maximized ? "restore" : "max"
                externalHover: win.maxButtonHovered
                onClicked: win.visibility === Window.Maximized ? win.showNormal() : win.showMaximized()
            }
            TitleButton { objectName: "closeButton"; glyph: "close"; danger: true; onClicked: win.close() }
        }
    }

    Rectangle {
        id: rail
        objectName: "rail"
        y: titleBar.height
        width: 80; height: parent.height - titleBar.height
        color: Theme.surface
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.border }
        Column {
            x: Theme.spaceSm; y: Theme.spaceMd
            spacing: Theme.spaceXs
            Repeater {
                model: win.sections
                delegate: RailItem {
                    required property string modelData
                    objectName: "rail_" + modelData
                    kind: modelData
                    label: i18n.t("section_" + modelData) + i18n.retranslate
                    active: win.section === modelData
                    onClicked: win.showSection(modelData)
                }
            }
        }
    }

    Item {
        id: pages
        objectName: "sectionHost"
        x: rail.width; y: titleBar.height
        width: parent.width - rail.width; height: parent.height - titleBar.height

        SectionPage {
            objectName: "page_general"
            anchors.fill: parent
            visible: win.section === "general"
            title: i18n.t("section_general") + i18n.retranslate
            description: i18n.t("section_general_desc") + i18n.retranslate
            Text { text: i18n.t("section_coming_soon") + i18n.retranslate; color: Theme.textFaint
                   font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody }
        }
        SectionPage {
            objectName: "page_shortcuts"
            anchors.fill: parent
            visible: win.section === "shortcuts"
            title: i18n.t("section_shortcuts") + i18n.retranslate
            description: i18n.t("section_shortcuts_desc") + i18n.retranslate
            Text { text: i18n.t("section_coming_soon") + i18n.retranslate; color: Theme.textFaint
                   font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody }
        }
        SectionPage {
            objectName: "page_aliases"
            anchors.fill: parent
            visible: win.section === "aliases"
            title: i18n.t("section_aliases") + i18n.retranslate
            description: i18n.t("section_aliases_desc") + i18n.retranslate
            Text { text: i18n.t("section_coming_soon") + i18n.retranslate; color: Theme.textFaint
                   font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody }
        }
        SectionPage {
            objectName: "page_diagnostics"
            anchors.fill: parent
            visible: win.section === "diagnostics"
            title: i18n.t("section_diagnostics") + i18n.retranslate
            description: i18n.t("section_diagnostics_desc") + i18n.retranslate
            Text { text: i18n.t("section_coming_soon") + i18n.retranslate; color: Theme.textFaint
                   font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody }
        }
    }
}
```

- [ ] **Step 6: Run the QML test to verify it passes**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_app_window_qml -v`
Expected: 7 tests OK.

- [ ] **Step 7: Add the strings** — in `companion/app.py` `STRINGS`, after the `"search_placeholder"` entry:

```python
    # App window
    "app_window_title": {"en": "Settings", "pt": "Configurações"},
    "section_general": {"en": "General", "pt": "Geral"},
    "section_shortcuts": {"en": "Shortcuts", "pt": "Atalhos"},
    "section_aliases": {"en": "Aliases", "pt": "Aliases"},
    "section_diagnostics": {"en": "Diagnostics", "pt": "Diagnóstico"},
    "section_general_desc": {"en": "How FX.palette looks and behaves. Changes apply immediately.",
                             "pt": "Aparência e comportamento do FX.palette. As mudanças valem na hora."},
    "section_shortcuts_desc": {"en": "Pick an action and press the keys. F13–F24 work well with Stream Deck.",
                               "pt": "Escolha uma ação e pressione as teclas. F13–F24 funcionam bem com o Stream Deck."},
    "section_aliases_desc": {"en": "Short names for effects, presets, labels and actions.",
                             "pt": "Nomes curtos para efeitos, presets, labels e ações."},
    "section_diagnostics_desc": {"en": "Checks that FX.palette can reach Premiere, and fixes for what it can't.",
                                 "pt": "Verifica se o FX.palette alcança o Premiere, e como corrigir o que falhar."},
    "section_coming_soon": {"en": "This section arrives in a later step.", "pt": "Esta seção chega em uma próxima etapa."},
    "tray_app_window_preview": {"en": "App window (preview)", "pt": "Janela do app (prévia)"},
```

- [ ] **Step 8: Open it from the palette — write the failing boot test** — in `companion/tests/test_palette_boot.py`, before `def test_selection_moves(self):`:

```python
    def test_app_window_opens_on_the_requested_section(self):
        self.palette.show_app_window("shortcuts")
        self._settle(0.2)
        window = self.palette.app_window
        self.assertIsNotNone(window)
        self.assertTrue(window.isVisible())
        self.assertEqual(window.property("section"), "shortcuts")
        # A second call reuses the same window.
        self.palette.show_app_window("general")
        self._settle(0.1)
        self.assertIs(self.palette.app_window, window)
        self.assertEqual(window.property("section"), "general")
        window.close()
        self._settle(0.1)
        self.assertFalse(window.isVisible())
```

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_palette_boot.PaletteBootTests.test_app_window_opens_on_the_requested_section -v`
Expected: FAIL — `AttributeError: 'QtEffectPalette' object has no attribute 'show_app_window'`.

- [ ] **Step 9: Implement it in `companion/app.py`**
   - Import: `from window_control import PaletteWindowController, QuickWindowAdapter, ShadowMarginPassThrough` → add a line below it: `from window_chrome import ChromeMetrics, WindowChrome`.
   - `QtEffectPalette.__init__`: after `self._exiting = False` add `        self.app_window = None` and `        self._app_window_chrome = None`.
   - Add these methods to `QtEffectPalette`, before `def request_exit(self):`:

```python
    def _app_window_context(self) -> dict:
        """Section view-models the app window binds to; set before AppWindow.qml loads."""
        return {}

    def show_app_window(self, section: str = "general"):
        if self.app_window is None:
            self.app_window = self.qml_host.load_app_window(self._app_window_context())
        window = self.app_window
        window.showSection(section)
        first_show = self._app_window_chrome is None
        window.show()
        if first_show:
            # The native frame is only replaced once the window has a real handle.
            self._app_window_chrome = WindowChrome(window, ChromeMetrics(
                title_height=int(window.property("chromeTitleHeight")),
                button_width=int(window.property("chromeButtonWidth")),
            ))
            self._app_window_chrome.attach()
        window.raise_()
        window.requestActivate()
```

   - `SystemTrayController`: add

```python
    def _show_app_window(self, icon=None, item=None):
        self._run_on_ui(lambda: self.palette.show_app_window("general"))
```

   and in `start()`, after the `tray_edit_hotkeys` menu item, add (DEV builds only, until Plan D switches the real entries over):

```python
                pystray.MenuItem(lambda item: tr("tray_app_window_preview"), self._show_app_window,
                                 visible=app_log.DEV_BUILD),
```

- [ ] **Step 10: Run the tests**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_palette_boot test_app_window_qml -v`
Expected: PASS.

- [ ] **Step 11: Full suite, lint, and a real render** — `python -m pyflakes companion/*.py && npm run validate` (PASS). Then render the window on the real platform (not offscreen) and look at it before handing over: title bar with logo, "FX.palette · Settings", three drawn buttons; the 80 px rail with four labelled icons, General active; the General page header.

- [ ] **Step 12: Commit**

```bash
git add companion/qml/AppWindow.qml companion/qml/AppLogo.qml companion/qml/TitleButton.qml companion/qml/AppIcon.qml companion/qml/RailItem.qml companion/qml/SectionHeader.qml companion/qml/SectionPage.qml companion/qml_host.py companion/app.py companion/tests/test_app_window_qml.py companion/tests/test_palette_boot.py
git commit -m "feat(app-window): add the app window shell with our own title bar and the section rail"
```

---
### Task 5: The General section

**Files:**
- Create: `companion/settings_view_models.py`, `companion/qml/Card.qml`, `companion/qml/SettingRow.qml`, `companion/qml/Switch.qml`, `companion/qml/Select.qml`, `companion/qml/Keycap.qml`, `companion/qml/GeneralSection.qml`
- Modify: `companion/qml_host.py`, `companion/qml/Palette.qml`, `companion/qml/Theme.qml`, `companion/qml/AppWindow.qml`, `companion/app.py`
- Test: `companion/tests/test_settings_view_models.py`, `companion/tests/test_app_window_qml.py`, `companion/tests/test_palette_boot.py`

**Interfaces:**
- Consumes: `QmlPaletteHost.load_app_window`, `QtEffectPalette.show_app_window`, `_app_window_context` (Task 4).
- Produces:
  - `settings_view_models.SettingsServices` protocol: `current_language() -> str`, `set_language(code: str) -> None`, `load_preferences() -> dict` (`{"animations": bool, "reconstructEasing": bool}`), `save_preferences(*, animations: bool, reconstruct_easing: bool) -> None`, `startup_enabled() -> bool`, `set_startup_enabled(enabled: bool) -> bool`, `translate(key: str, **kwargs) -> str`.
  - `GeneralSettingsViewModel(services)`: properties `language`, `languages` (list of `{"code", "label"}`), `languageIndex`, `animations`, `reconstructEasing`, `startWithWindows`, `startupError`; slots `refresh()`, `set_language(code)`, `set_animations(on)`, `set_reconstruct_easing(on)`, `set_start_with_windows(on)`.
  - `app.AppSettingsServices(palette)`; `QtEffectPalette.general_settings`, `QtEffectPalette.tray`; `SystemTrayController.refresh_menu()`; `PaletteMetrics.set_animations_enabled(bool)` (notifying), `QmlPaletteHost.set_animations_enabled(bool)`; `Theme.danger`.

- [ ] **Step 1: Write the failing view-model test** — `companion/tests/test_settings_view_models.py`:

```python
"""The app window's section view-models, headless, against a fake services object."""

from __future__ import annotations

import unittest

from settings_view_models import GeneralSettingsViewModel


class FakeSettingsServices:
    def __init__(self):
        self.language = "en"
        self.prefs = {"animations": True, "reconstructEasing": True}
        self.startup = False
        self.startup_allowed = True
        self.calls = []

    def current_language(self):
        return self.language

    def set_language(self, code):
        self.calls.append(("set_language", code))
        self.language = code

    def load_preferences(self):
        return dict(self.prefs)

    def save_preferences(self, *, animations, reconstruct_easing):
        self.calls.append(("save_preferences", animations, reconstruct_easing))
        self.prefs = {"animations": animations, "reconstructEasing": reconstruct_easing}

    def startup_enabled(self):
        return self.startup

    def set_startup_enabled(self, enabled):
        self.calls.append(("set_startup_enabled", enabled))
        if not self.startup_allowed:
            return False
        self.startup = enabled
        return True

    def translate(self, key, **kwargs):
        return key


class GeneralSettingsViewModelTests(unittest.TestCase):
    def setUp(self):
        self.services = FakeSettingsServices()
        self.vm = GeneralSettingsViewModel(self.services)

    def test_reads_the_current_settings(self):
        self.assertEqual(self.vm.language, "en")
        self.assertEqual(self.vm.languageIndex, 0)
        self.assertEqual([entry["code"] for entry in self.vm.languages], ["en", "pt"])
        self.assertTrue(self.vm.animations)
        self.assertTrue(self.vm.reconstructEasing)
        self.assertFalse(self.vm.startWithWindows)
        self.assertEqual(self.vm.startupError, "")

    def test_animations_apply_and_save_immediately(self):
        seen = []
        self.vm.animationsChanged.connect(lambda: seen.append(self.vm.animations))
        self.vm.set_animations(False)
        self.assertEqual(self.services.calls, [("save_preferences", False, True)])
        self.assertEqual(seen, [False])
        self.vm.set_animations(False)  # no change, no second save
        self.assertEqual(len(self.services.calls), 1)

    def test_reconstruct_easing_saves_with_the_current_animations(self):
        self.vm.set_reconstruct_easing(False)
        self.assertEqual(self.services.calls, [("save_preferences", True, False)])
        self.assertFalse(self.vm.reconstructEasing)

    def test_language_switches_through_the_services(self):
        self.vm.set_language("pt")
        self.assertEqual(self.services.calls, [("set_language", "pt")])
        self.assertEqual(self.vm.language, "pt")
        self.assertEqual(self.vm.languageIndex, 1)

    def test_unknown_or_unchanged_language_is_ignored(self):
        self.vm.set_language("xx")
        self.vm.set_language("en")
        self.assertEqual(self.services.calls, [])

    def test_start_with_windows_when_windows_allows_it(self):
        self.vm.set_start_with_windows(True)
        self.assertTrue(self.vm.startWithWindows)
        self.assertEqual(self.vm.startupError, "")

    def test_start_with_windows_refused_keeps_the_old_state_and_says_so(self):
        self.services.startup_allowed = False
        self.vm.set_start_with_windows(True)
        self.assertFalse(self.vm.startWithWindows)
        self.assertEqual(self.vm.startupError, "settings_startup_failed")
        self.services.startup_allowed = True
        self.vm.set_start_with_windows(True)
        self.assertTrue(self.vm.startWithWindows)
        self.assertEqual(self.vm.startupError, "")

    def test_refresh_picks_up_changes_made_elsewhere(self):
        seen = []
        self.vm.languageChanged.connect(lambda: seen.append(self.vm.language))
        self.services.language = "pt"   # e.g. switched from the tray
        self.vm.refresh()
        self.assertEqual(seen, ["pt"])
        self.assertEqual(self.vm.languageIndex, 1)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_settings_view_models -v`
Expected: ERROR — `ModuleNotFoundError: No module named 'settings_view_models'`.

- [ ] **Step 3: Write `companion/settings_view_models.py`**

```python
"""View-models for the app window's sections.

Pure Python QObjects: no QML, and no import of app.py. Every rule runs against an injected
SettingsServices (app.py supplies AppSettingsServices; the tests supply a fake), the same
pattern as the palette's QueryServices. Changes apply immediately -- there is no Save.
"""

from __future__ import annotations

from typing import Protocol

from PySide6 import QtCore

LANGUAGES = (("en", "English"), ("pt", "Português"))


class SettingsServices(Protocol):
    def current_language(self) -> str: ...
    def set_language(self, code: str) -> None: ...        # saves, then switches palette and tray live
    def load_preferences(self) -> dict: ...                # {"animations": bool, "reconstructEasing": bool}
    def save_preferences(self, *, animations: bool, reconstruct_easing: bool) -> None: ...
    def startup_enabled(self) -> bool: ...
    def set_startup_enabled(self, enabled: bool) -> bool: ...  # False when Windows refused
    def translate(self, key: str, **kwargs) -> str: ...


class GeneralSettingsViewModel(QtCore.QObject):
    languageChanged = QtCore.Signal()
    animationsChanged = QtCore.Signal()
    reconstructEasingChanged = QtCore.Signal()
    startWithWindowsChanged = QtCore.Signal()
    startupErrorChanged = QtCore.Signal()

    def __init__(self, services: SettingsServices, parent=None):
        super().__init__(parent)
        self._services = services
        self._language = ""
        self._animations = True
        self._reconstruct_easing = True
        self._start_with_windows = False
        self._startup_error = ""
        self.refresh()

    # --- properties -----------------------------------------------------------------

    @QtCore.Property(str, notify=languageChanged)
    def language(self) -> str:
        return self._language

    @QtCore.Property(int, notify=languageChanged)
    def languageIndex(self) -> int:
        codes = [code for code, _label in LANGUAGES]
        return codes.index(self._language) if self._language in codes else 0

    @QtCore.Property("QVariantList", constant=True)
    def languages(self) -> list:
        return [{"code": code, "label": label} for code, label in LANGUAGES]

    @QtCore.Property(bool, notify=animationsChanged)
    def animations(self) -> bool:
        return self._animations

    @QtCore.Property(bool, notify=reconstructEasingChanged)
    def reconstructEasing(self) -> bool:
        return self._reconstruct_easing

    @QtCore.Property(bool, notify=startWithWindowsChanged)
    def startWithWindows(self) -> bool:
        return self._start_with_windows

    @QtCore.Property(str, notify=startupErrorChanged)
    def startupError(self) -> str:
        return self._startup_error

    # --- commands -------------------------------------------------------------------

    @QtCore.Slot()
    def refresh(self) -> None:
        """Re-read everything; settings can change elsewhere (the tray's language menu)."""
        prefs = self._services.load_preferences()
        self._set("_language", self._services.current_language(), self.languageChanged)
        self._set("_animations", bool(prefs.get("animations", True)), self.animationsChanged)
        self._set("_reconstruct_easing", bool(prefs.get("reconstructEasing", True)),
                  self.reconstructEasingChanged)
        self._set("_start_with_windows", bool(self._services.startup_enabled()),
                  self.startWithWindowsChanged)

    @QtCore.Slot(str)
    def set_language(self, code: str) -> None:
        if code not in dict(LANGUAGES) or code == self._language:
            return
        self._services.set_language(code)
        self._set("_language", code, self.languageChanged)

    @QtCore.Slot(bool)
    def set_animations(self, on: bool) -> None:
        if bool(on) == self._animations:
            return
        self._services.save_preferences(animations=bool(on), reconstruct_easing=self._reconstruct_easing)
        self._set("_animations", bool(on), self.animationsChanged)

    @QtCore.Slot(bool)
    def set_reconstruct_easing(self, on: bool) -> None:
        if bool(on) == self._reconstruct_easing:
            return
        self._services.save_preferences(animations=self._animations, reconstruct_easing=bool(on))
        self._set("_reconstruct_easing", bool(on), self.reconstructEasingChanged)

    @QtCore.Slot(bool)
    def set_start_with_windows(self, on: bool) -> None:
        if bool(on) == self._start_with_windows:
            return
        allowed = self._services.set_startup_enabled(bool(on))
        state = bool(on) if allowed else bool(self._services.startup_enabled())
        self._set("_start_with_windows", state, self.startWithWindowsChanged)
        error = "" if allowed else self._services.translate("settings_startup_failed")
        self._set("_startup_error", error, self.startupErrorChanged)

    def _set(self, attribute: str, value, signal) -> None:
        if getattr(self, attribute) != value:
            setattr(self, attribute, value)
            signal.emit()
```

- [ ] **Step 4: Run it to verify it passes**

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_settings_view_models -v`
Expected: 8 tests OK.

- [ ] **Step 5: Make the animations preference live** — in `companion/qml_host.py`, in `PaletteMetrics` add the signal and replace the constant property:

```python
    animationsEnabledChanged = QtCore.Signal()
```

```python
    @QtCore.Property(bool, notify=animationsEnabledChanged)
    def animationsEnabled(self) -> bool:
        return self._animations_enabled

    def set_animations_enabled(self, enabled: bool) -> None:
        if bool(enabled) != self._animations_enabled:
            self._animations_enabled = bool(enabled)
            self.animationsEnabledChanged.emit()
```

and add to `QmlPaletteHost`, after `retranslate`:

```python
    def set_animations_enabled(self, enabled: bool) -> None:
        """Both windows share metrics, so one call switches every animation."""
        self._metrics.set_animations_enabled(enabled)
```

In `companion/qml/Palette.qml` replace `    Component.onCompleted: Theme.animationsEnabled = metrics.animationsEnabled` with:

```qml
    // Live: switching "Interface animations" in the app window reaches every Behavior.
    Binding { target: Theme; property: "animationsEnabled"; value: metrics.animationsEnabled }
```

In `companion/qml/Theme.qml`, in the semantic block after `offline`, add:

```qml
    readonly property color danger:  "#F06A6A"
```

- [ ] **Step 6: Create the controls**

`companion/qml/Card.qml`:

```qml
import QtQuick
import "."

// A group of setting rows on a raised surface.
Rectangle {
    default property alias rows: rowsColumn.data
    width: parent ? parent.width : 0
    height: rowsColumn.implicitHeight
    radius: Theme.radiusMd
    color: Theme.surfaceRaised
    border.color: Theme.border
    Column { id: rowsColumn; width: parent.width }
}
```

`companion/qml/SettingRow.qml`:

```qml
import QtQuick
import "."

// Label (and an optional hint or inline error) on the left, the control on the right.
Item {
    id: row
    property string label
    property string hint: ""
    property string error: ""
    property bool divider: false
    default property alias trailing: slot.data

    width: parent ? parent.width : 0
    height: Math.max(50, texts.implicitHeight + 2 * Theme.spaceMd)

    Rectangle {
        visible: row.divider
        x: Theme.spaceLg; width: parent.width - 2 * Theme.spaceLg; height: 1
        color: Theme.border
    }
    Column {
        id: texts
        anchors.left: parent.left; anchors.leftMargin: Theme.spaceLg
        anchors.right: slot.left; anchors.rightMargin: Theme.spaceLg
        anchors.verticalCenter: parent.verticalCenter
        spacing: 3
        Text {
            width: parent.width
            text: row.label; color: Theme.text; elide: Text.ElideRight
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody; font.weight: Font.Medium
        }
        Text {
            visible: row.hint.length > 0 && row.error.length === 0
            width: parent.width
            text: row.hint; color: Theme.textFaint; wrapMode: Text.WordWrap
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
        }
        Text {
            objectName: "rowError"
            visible: row.error.length > 0
            width: parent.width
            text: row.error; color: Theme.danger; wrapMode: Text.WordWrap
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
        }
    }
    Item {
        id: slot
        anchors.right: parent.right; anchors.rightMargin: Theme.spaceLg
        anchors.verticalCenter: parent.verticalCenter
        width: childrenRect.width; height: childrenRect.height
    }
}
```

`companion/qml/Switch.qml`:

```qml
import QtQuick
import "."

// `checked` mirrors the view-model; a click only *asks* (toggled), so a refused change
// (Windows declining start-up, say) leaves the switch where it was.
Item {
    id: control
    property bool checked: false
    signal toggled(bool checked)

    width: 36; height: 20
    activeFocusOnTab: true
    Accessible.role: Accessible.CheckBox
    Accessible.checked: checked

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: control.checked ? Theme.accent : Theme.surfaceOverlay
        border.color: control.checked || control.activeFocus ? Theme.accent : Theme.border
        Behavior on color {
            enabled: Theme.animationsEnabled
            ColorAnimation { duration: Theme.durFast }
        }
    }
    Rectangle {
        width: 14; height: 14; radius: 7; y: 3
        x: control.checked ? control.width - width - 3 : 3
        color: "white"
        Behavior on x {
            enabled: Theme.animationsEnabled
            NumberAnimation { duration: Theme.durFast; easing.type: Theme.easeStandard }
        }
    }
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: control.toggled(!control.checked)
    }
    Keys.onSpacePressed: control.toggled(!control.checked)
}
```

`companion/qml/Select.qml`:

```qml
import QtQuick
import QtQuick.Controls
import "."

// A themed dropdown over the Basic-style ComboBox.
ComboBox {
    id: control
    implicitWidth: 180
    implicitHeight: 30
    font.family: Theme.fontFamily
    font.pixelSize: Theme.sizeBody

    background: Rectangle {
        radius: Theme.radiusSm + 1
        color: Theme.surfaceOverlay
        border.color: control.activeFocus || control.popup.visible ? Theme.accent : Theme.border
    }
    contentItem: Text {
        leftPadding: Theme.spaceMd; rightPadding: 28
        text: control.displayText; color: Theme.text; font: control.font
        verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
    }
    indicator: Canvas {
        x: control.width - width - Theme.spaceMd
        y: (control.height - height) / 2
        width: 9; height: 5
        onPaint: {
            const c = getContext("2d")
            c.reset()
            c.strokeStyle = "" + Theme.textMuted
            c.lineWidth = 1.4
            c.beginPath(); c.moveTo(0.5, 0.5); c.lineTo(4.5, 4.5); c.lineTo(8.5, 0.5); c.stroke()
        }
    }
    delegate: ItemDelegate {
        required property var modelData
        required property int index
        width: control.width - 8
        highlighted: control.highlightedIndex === index
        contentItem: Text {
            text: control.textRole ? parent.modelData[control.textRole] : parent.modelData
            color: Theme.text; font: control.font; verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: Theme.radiusSm
            color: parent.highlighted ? Theme.surfaceOverlay : "transparent"
        }
    }
    popup: Popup {
        y: control.height + 4
        width: control.width
        padding: 4
        implicitHeight: contentItem.implicitHeight + 8
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
        }
        background: Rectangle {
            radius: Theme.radiusMd
            color: Theme.surfaceRaised
            border.color: Theme.border
        }
    }
}
```

`companion/qml/Keycap.qml`:

```qml
import QtQuick
import "."

Rectangle {
    property string key
    height: 22
    width: Math.max(22, keyText.implicitWidth + 12)
    radius: 5
    color: Theme.surfaceOverlay
    border.color: Theme.border
    Text {
        id: keyText
        anchors.centerIn: parent
        text: parent.key; color: Theme.textMuted
        font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Font.Medium
    }
}
```

- [ ] **Step 7: Create `companion/qml/GeneralSection.qml`** (binds to the `general` context property)

```qml
import QtQuick
import "."

Column {
    objectName: "generalSection"
    width: parent ? parent.width : 0
    spacing: Theme.spaceLg

    Card {
        SettingRow {
            label: i18n.t("settings_language") + i18n.retranslate
            Select {
                id: languageSelect
                objectName: "languageSelect"
                model: general.languages
                textRole: "label"
                currentIndex: general.languageIndex
                onActivated: (index) => {
                    general.set_language(general.languages[index].code)
                    // Activation broke the binding; restore it so tray changes show up here.
                    languageSelect.currentIndex = Qt.binding(() => general.languageIndex)
                }
            }
        }
        SettingRow {
            divider: true
            label: i18n.t("settings_animations") + i18n.retranslate
            hint: i18n.t("settings_animations_hint") + i18n.retranslate
            Switch { objectName: "animationsSwitch"; checked: general.animations
                     onToggled: (on) => general.set_animations(on) }
        }
        SettingRow {
            divider: true
            label: i18n.t("settings_easing") + i18n.retranslate
            hint: i18n.t("settings_easing_hint") + i18n.retranslate
            Switch { objectName: "easingSwitch"; checked: general.reconstructEasing
                     onToggled: (on) => general.set_reconstruct_easing(on) }
        }
        SettingRow {
            objectName: "startupRow"
            divider: true
            label: i18n.t("settings_startup") + i18n.retranslate
            error: general.startupError
            Switch { objectName: "startupSwitch"; checked: general.startWithWindows
                     onToggled: (on) => general.set_start_with_windows(on) }
        }
    }

    Card {
        SettingRow {
            label: i18n.t("settings_palette_shortcut") + i18n.retranslate
            hint: i18n.t("settings_palette_shortcut_hint") + i18n.retranslate
            Row { spacing: Theme.spaceXs; Keycap { key: "Ctrl" } Keycap { key: "Space" } }
        }
        SettingRow {
            divider: true
            label: i18n.t("settings_quit_shortcut") + i18n.retranslate
            Row { spacing: Theme.spaceXs; Keycap { key: "Ctrl" } Keycap { key: "Q" } }
        }
    }
}
```

In `companion/qml/AppWindow.qml`, inside `SectionPage { objectName: "page_general" ... }`, replace the placeholder `Text { ... section_coming_soon ... }` with `GeneralSection {}`.

- [ ] **Step 8: Write the failing QML test** — in `companion/tests/test_app_window_qml.py`, the window now binds to `general`, so the shell tests must provide it too. Replace `AppWindowShellTests.context` with:

```python
    def context(self):
        from settings_view_models import GeneralSettingsViewModel
        from test_settings_view_models import FakeSettingsServices
        self.services = FakeSettingsServices()
        self.general = GeneralSettingsViewModel(self.services)
        return {"general": self.general}
```

and append:

```python
class GeneralSectionTests(AppWindowShellTests):
    """The shell tests rerun, plus the General section's own."""

    def _find_in(self, parent, name):
        for child in parent.childItems():
            if child.objectName() == name:
                return child
            found = self._find_in(child, name)
            if found is not None:
                return found
        return None

    def _click(self, name):
        from PySide6 import QtTest
        item = self._find(name)
        center = item.mapToScene(QtCore.QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QtTest.QTest.mouseClick(self.window, QtCore.Qt.MouseButton.LeftButton,
                                QtCore.Qt.KeyboardModifier.NoModifier, center)
        self._settle(0.05)

    def test_switches_mirror_the_view_model(self):
        self.assertTrue(self._find("animationsSwitch").property("checked"))
        self.assertFalse(self._find("startupSwitch").property("checked"))

    def test_clicking_a_switch_applies_immediately(self):
        self._click("animationsSwitch")
        self.assertEqual(self.services.calls, [("save_preferences", False, True)])
        self.assertFalse(self._find("animationsSwitch").property("checked"))

    def test_a_refused_change_shows_inline_and_the_switch_stays(self):
        self.services.startup_allowed = False
        self._click("startupSwitch")
        self.assertFalse(self._find("startupSwitch").property("checked"))
        error = self._find_in(self._find("startupRow"), "rowError")
        self.assertTrue(error.isVisible())
        self.assertEqual(error.property("text"), "settings_startup_failed")

    def test_language_select_follows_the_view_model(self):
        select = self._find("languageSelect")
        self.assertEqual(select.property("currentIndex"), 0)
        self.services.language = "pt"
        self.general.refresh()
        self._settle(0.05)
        self.assertEqual(select.property("currentIndex"), 1)
```

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_app_window_qml -v`
Expected: all shell and General tests PASS (Steps 5–7 already provide the section and its controls).

- [ ] **Step 9: Wire it into the app** — in `companion/app.py`:
   - Import: `from settings_view_models import GeneralSettingsViewModel`.
   - Strings, after `"tray_app_window_preview"`:

```python
    "settings_language": {"en": "Language", "pt": "Idioma"},
    "settings_animations": {"en": "Interface animations", "pt": "Animações da interface"},
    "settings_animations_hint": {"en": "Slides, fades and the moving selection",
                                 "pt": "Deslizes, esmaecimentos e a seleção que se move"},
    "settings_easing": {"en": "Reconstruct preset easing", "pt": "Recriar o easing dos presets"},
    "settings_easing_hint": {"en": "More faithful keyframe curves, slightly slower",
                             "pt": "Curvas de keyframe mais fiéis, um pouco mais lento"},
    "settings_startup": {"en": "Start with Windows", "pt": "Iniciar com o Windows"},
    "settings_startup_failed": {"en": "Windows didn't allow this change.",
                                "pt": "O Windows não permitiu esta mudança."},
    "settings_palette_shortcut": {"en": "Open the palette", "pt": "Abrir a paleta"},
    "settings_palette_shortcut_hint": {"en": "Global shortcut, works over Premiere",
                                       "pt": "Atalho global, funciona sobre o Premiere"},
    "settings_quit_shortcut": {"en": "Quit FX.palette", "pt": "Encerrar o FX.palette"},
```

   - Add, next to `AppQueryServices`:

```python
class AppSettingsServices:
    """The app window's view-models reach settings and the running app only through this."""

    def __init__(self, palette):
        self.palette = palette

    def current_language(self) -> str:
        return CURRENT_LANGUAGE

    def set_language(self, code: str) -> None:
        set_language(code)
        self.palette.on_language_changed()
        tray = getattr(self.palette, "tray", None)
        if tray is not None:
            tray.refresh_menu()

    def load_preferences(self) -> dict:
        return load_app_preferences()

    def save_preferences(self, *, animations: bool, reconstruct_easing: bool) -> None:
        save_app_preferences(animations=animations, reconstruct_easing=reconstruct_easing)
        self.palette.animations_enabled = animations
        self.palette.reconstruct_easing_enabled = reconstruct_easing
        self.palette.qml_host.set_animations_enabled(animations)

    def startup_enabled(self) -> bool:
        return startup_registry_enabled()

    def set_startup_enabled(self, enabled: bool) -> bool:
        return set_startup_registry_enabled(enabled)

    def translate(self, key: str, **kwargs) -> str:
        return tr(key, **kwargs)
```

   - `QtEffectPalette.__init__`: after `self._app_window_chrome = None` add `        self.tray = None`; after `self._build()` add `        self.general_settings = GeneralSettingsViewModel(AppSettingsServices(self))`.
   - `_app_window_context` returns `{"general": self.general_settings}`.
   - `show_app_window`: first line `        self.general_settings.refresh()` (start-up or language may have changed elsewhere).
   - `on_language_changed`: at the end add

```python
        general = getattr(self, "general_settings", None)
        if general is not None:
            general.refresh()
```

   - `SystemTrayController`: add

```python
    def refresh_menu(self):
        """Re-read the menu's labels (they are callables over tr())."""
        if self.icon is not None:
            try:
                self.icon.update_menu()
            except Exception:
                pass
```

   and in `_set_language` replace the `if self.icon is not None: try: self.icon.update_menu() ...` block with `        self.refresh_menu()`.
   - `main()`: after `tray    = SystemTrayController(palette)` add `    palette.tray = tray`.

- [ ] **Step 10: Boot test for the live wiring** — in `companion/tests/test_palette_boot.py`, before `def test_selection_moves(self):`:

```python
    def test_general_animations_switch_reaches_the_palette_live(self):
        from unittest import mock
        with mock.patch.object(app, "save_app_preferences") as save:  # never the real settings file
            original = self.palette.animations_enabled
            try:
                self.palette.general_settings.set_animations(not original)
                self._settle(0.05)
                save.assert_called_once()
                self.assertEqual(self.palette.animations_enabled, not original)
                theme = self.palette.window.property("themeProbe")
                self.assertEqual(theme.property("animationsEnabled"), not original)
            finally:
                self.palette.general_settings.set_animations(original)
```

Run: `cd companion/tests && QT_QPA_PLATFORM=offscreen PYTHONPATH="..;." python -m unittest test_palette_boot -v`
Expected: PASS.

- [ ] **Step 11: Full suite, lint, render** — `python -m pyflakes companion/*.py && npm run validate` (PASS). Render the window on the real platform, General section, in English and in Portuguese, and check it against layout E before handing over.

- [ ] **Step 12: Commit**

```bash
git add companion/settings_view_models.py companion/qml/Card.qml companion/qml/SettingRow.qml companion/qml/Switch.qml companion/qml/Select.qml companion/qml/Keycap.qml companion/qml/GeneralSection.qml companion/qml/AppWindow.qml companion/qml/Palette.qml companion/qml/Theme.qml companion/qml_host.py companion/app.py companion/tests/test_settings_view_models.py companion/tests/test_app_window_qml.py companion/tests/test_palette_boot.py
git commit -m "feat(app-window): add the General section, applied live"
```

---

## After Plan A

Ask the user to try the DEV tray item "App window (preview)" in their real session: drag, resize, snap, snap layouts, maximise/restore, close-then-reopen (state kept), each General setting taking effect live (language switches palette, window and tray; animations off stops the palette's motion; start with Windows). Record the result in `TECHNICAL_PLAN.md`. Then write Plan B (Shortcuts) against the code as it stands.
