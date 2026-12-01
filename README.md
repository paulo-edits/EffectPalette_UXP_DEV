# FX.palette

Floating search palette companion (`companion/`, Python + PySide6/QML) paired with a headless UXP plugin (`index.js`, `execution-adapter.js`, `transport.js`, `manifest.json`) for **Adobe Premiere Pro 25.6+** on Windows.

## Architecture

- **Companion (`companion/`):** Qt/QML floating search window, system tray, global hotkeys, custom shortcut/alias editor, Diagnostics, and `.kys` Premiere shortcut inspector/repair (`companion/premiere_kys.py`).
- **Headless UXP Plugin (`index.js`, `execution-adapter.js`, `transport.js`):** Runs inside Premiere without any panel UI. Declares one headless command entrypoint (`Reconnect FX.palette Companion` / `reconnectCompanion`) required by UXP Manifest v5, plus `localFileSystem: fullAccess` (auto-restores the user's `.prfpset` catalog token) and `ws://localhost:58756` network access.
- **Transport:** Outbound-only token-authenticated WebSocket from the plugin to the companion server (`companion/uxp_execution_adapter.py`).

## Requirements

- **Windows 10/11 (x64)** with **Adobe Premiere Pro 25.6+**
- **Python 3.12+** with dependencies from `companion/requirements.txt` (`PySide6`, `pystray`, `Pillow`, `watchdog`, etc.)
- **Node.js 18+** for manifest/JS validation and UXP adapter unit tests
- **UXP Developer Tool (UDT) 2.2+** (for loading the unpacked plugin during development)
- **Inno Setup 6 + PyInstaller** (only for building the `.exe` installer via `packaging/build_release.ps1`)

## Development & Validation

Run the companion directly from source (close the installed tray app first so the single-instance mutex doesn't exit early):

```powershell
python companion/app.py
```

Run all automated off-host checks (manifest + JS syntax, 8 plugin JS test suites, and companion Python tests in an isolated temp data dir):

```powershell
npm run validate
```

Individual suites:

```powershell
npm run test:plugin
npm run test:companion
```

## Loading the Plugin in Premiere Pro (UDT)

1. Enable **Developer Mode** in Premiere Pro (**Settings > Plugins**).
2. Open **UXP Developer Tool** as Administrator and enable Developer Mode.
3. Click **Add Plugin** and select `manifest.json` from this repository.
4. Under **Connected Apps**, click **Load & Watch** on Premiere Pro.
5. Whenever `manifest.json` changes, click **Unload** and then **Load & Watch**. Code-only edits in `index.js`, `execution-adapter.js`, or `transport.js` reload via **Reload** / Watch.
6. The plugin exposes no panel UI; if you ever need to re-trigger the transport from Premiere, use **Window > UXP Plugins > FX.palette > Reconnect FX.palette Companion**.

## Packaging

Build the PyInstaller companion bundle and Inno Setup installer (requires `packaging/dist/com.effectpalette.uxp_premierepro.ccx` packaged from UDT):

```powershell
.\packaging\build_release.ps1
```

## Documentation Map

- [`STATUS.md`](STATUS.md) — Current product snapshot, verified capabilities, and recent audit notes.
- [`CAPABILITY_MATRIX.md`](CAPABILITY_MATRIX.md) — Host-tested Premiere UXP capabilities and known platform limits.
- [`TECHNICAL_PLAN.md`](TECHNICAL_PLAN.md) — Append-only implementation log by slice.
- [`TECH_DECISIONS.md`](TECH_DECISIONS.md) — Architecture & product policy decisions.
- [`docs/archive/`](docs/archive/) — Historical handoff, CEP comparison, and preset research notes.
