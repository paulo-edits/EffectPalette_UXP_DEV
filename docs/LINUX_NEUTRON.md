# FX.palette no Linux com Neutron

Guia para rodar o **companion nativo Linux (PySide6/QML)** conectado ao **plugin UXP do FX.palette** dentro do **Adobe Premiere Pro via [Neutron](https://github.com/Nico-LaFoucate/Neutron)** (KDE Plasma + Wayland).

## Arquitetura

- **Plugin UXP (`transport.js` + `manifest.json`):** roda dentro do Premiere Pro no prefixo Wine do Neutron. Como o `neutron-wine 11.10-278` ainda não implementa `Windows.Networking.Sockets.MessageWebSocket`, mantém `ws://localhost:58756` como primário (Windows intacto) e faz **fallback automático para HTTP long-poll em `http://localhost:58757`** via `fetch()` (`winhttp.dll`).
- **Companion nativo Linux (`companion/`):** PySide6/QML nativo (sem overhead de Wine na UI):
  - [`companion/neutron_env.py`](../companion/neutron_env.py): descoberta do prefixo Neutron (`FX_PALETTE_NEUTRON_PREFIX`, `NEUTRON_PREFIX`, `~/.config/collider/config.json`, `prefixes.json`, `~/Neutron-Prefixes/Adobe`), tradução Linux ↔ Windows (`C:\users\<user>\Documents\...` para symlinks e `Z:\...` para discos externos), IDs Wayland e settings XDG (`~/.config/FX.palette/settings.json`).
  - [`companion/uxp_execution_adapter.py`](../companion/uxp_execution_adapter.py): servidor WebSocket (`58756`) + HTTP long-poll (`58757`) com `_HttpClientAdapter` (`QtCore.QObject` com signals `textMessageReceived` / `disconnected`), tradução de caminhos de `.prfpset` e favoritos locais para Wine, e `diagnostics()` reportando o transporte/porta real.
  - **Helper Win32 persistente (`winegcc`):** [`companion/neutron_win32_helper.c`](../companion/neutron_win32_helper.c) + [`companion/neutron_win32.py`](../companion/neutron_win32.py). Compila sob demanda com o `winegcc` do próprio Neutron (~0.3s, sem Python no Wine) e roda em modo **`serve`** persistente (**~0.52 ms** de roundtrip vs ~412 ms por spawn de Wine) para:
    - **Labels / Label group** (`SendInput` com atalhos do `.kys`).
    - **`Add Tracks…` automático** (com hide prévio da paleta + retry `Shift+3` para foco na Timeline).
    - **`Paste Attributes` nativo** via **`OleSetClipboard` + COM `IDataObject`** (`PProAE/Exchange/TrackItem` sem `PPro/MZ/Cookie`), cache `.prfpset` pré-aquecido na abertura e **`match_clip_duration=True`** em [`companion/native_preset_apply.py`](../companion/native_preset_apply.py) para garantir timing `1.0x` mesmo quando `Scale Attribute Times` está marcado no diálogo do Premiere. Fallback automático para reconstrução UXP caso falhe.
  - **Integração Linux nativa em [`companion/app.py`](../companion/app.py):** tray nativo `QtWidgets.QSystemTrayIcon`, autostart XDG (`~/.config/autostart/fxpalette.desktop`), `/proc/<pid>/cmdline`, filtro de mutações no `watchdog` (`inotify`), `Nest` roteado automaticamente para API, barra de título única nativa do KDE Plasma, e IPC via `QLocalServer` (`--toggle`, `--open`, `--settings`, `--quit`).

## Passo a passo

### 1. Instalar o plugin UXP atualizado no Neutron
```bash
neutron plugins install packaging/dist/com.effectpalette.uxp_premierepro.ccx --prefix ~/Neutron-Prefixes/Adobe
```
*(Ou copiar `manifest.json` + `transport.js` atualizados para `.../AppData/Roaming/Adobe/UXP/Plugins/External/com.effectpalette.uxp_*/`.)*

### 2. Criar ambiente Python e instalar dependências
```bash
python3 -m venv .venv
.venv/bin/pip install -r companion/requirements.txt
```

### 3. Executar
```bash
./scripts/fxpalette-linux.sh
```
Atalhos rápidos: `--toggle`, `--settings`, `--quit`.

### 4. Registrar atalho global no KDE Plasma Wayland (`Ctrl+Space`)
```bash
.venv/bin/python scripts/install_linux_desktop.py --python .venv/bin/python --shortcut "Ctrl+Space" --register-kde-shortcut
```

## Host-tested (Premiere Pro 27.0 + `neutron-wine 11.10-278`, KDE Plasma Wayland, 2026-12-30)

- **Conexão & catálogos:** HTTP long-poll automático em `http://localhost:58757`, 491 efeitos, 225 transições, 3.220 presets, 19/19 atalhos `.kys` lidos.
- **Efeitos de vídeo:** nativos (`Drop Shadow`, `Transform`, `Gaussian Blur`) e third-party (`S_Glow` / Sapphire).
- **Efeitos de áudio:** `Studio Reverb`.
- **Presets `.prfpset`:**
  - Reconstrução UXP (`Slide IN UP`, 52 keyframes @ 60fps).
  - **`Paste Attributes` nativo** via `OleSetClipboard` + `serve` (~0.52 ms): **`Slide IN UP`** com curvas Bezier originais e timing `1.0x` exato (`match_clip_duration=True`), e presets com **`ArbVideoComponentParam`** (ex.: `Magic Bullet Looks`).
- **Transições de vídeo:** `Cross Dissolve New` (`Enter` início · `Shift+Enter` fim · `Ctrl+Enter` ambos).
- **Itens genéricos:** `Adjustment Layer` (primeira importação do template mais lenta; instantâneo nas próximas).
- **Favoritos locais (SSD externo):** `Speedlines.mp4` via `Z:\run\media\...` (vídeo + áudio inseridos e verificados).
- **Nest clips (API):** `FXN-001` (vídeo + áudio renomeados, bin `Nested Clips` criada e arquivado).
- **Labels / Label group:** via `SendInput` no helper Win32 persistente.
- **`Add Tracks…` automático:** detectou `videoAvailable: False`, abriu/confirmou o diálogo e inseriu `Speedlines.mp4` em `videoTrackIndex: 4` com `trackFallback: False`.
- **Ações rápidas:** `removeEffects` e `setIntrinsicParam` (`scale: 150`).
- **UI & desktop:** `Ctrl+Space` global no KDE Wayland, tray nativo Qt, Settings com barra de título única KDE, autostart XDG, Diagnostics **8/8 verde (`0.58.1`)**.

## Diferenças / limites conhecidos no Linux

- **Checkboxes do `Paste Attributes` (`BitBlt`/`PrintWindow`):** no DirectComposition/DXVK do Neutron a captura GDI vem preta, então não há leitura automática de checkboxes (`Motion`/`Opacity`/`Scale Attribute Times`). *(Para presets `Anchor In`/`Anchor Out`, `match_clip_duration=True` garante timing `1.0x` independente do checkbox; captura silenciosa via `spectacle -a -b -n` foi validada em 349 ms caso queira automatizar isso no futuro.)*
- **Atalhos customizados "somente no Premiere" (`premiere_is_focused()`):** ainda não ativos sob Wayland (`Ctrl+Space` global via KDE funciona normal).
- **Margin click-through (`WS_EX_TRANSPARENT`):** no-op sob Wayland.
- **Nest nativo:** roteado propositalmente para **API** (`timeline.createNest`).
- **Macros / Combos:** aguardando rework geral planejado.
- **Empacotamento:** roda via `.venv` + `scripts/fxpalette-linux.sh` + `scripts/install_linux_desktop.py` (sem instalador standalone ainda).
- **Transição clicando só na ponta vermelha / corte (`[` / `][`):** limitação oficial da API UXP (`TrackItemSelection` expõe apenas `getTrackItems()`).
