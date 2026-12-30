# FX.palette no Linux com Neutron

Guia para rodar o **companion nativo Linux (PySide6/QML)** conectado ao **plugin UXP do FX.palette** dentro do **Adobe Premiere Pro via [Neutron](https://github.com/Nico-LaFoucate/Neutron)** (KDE Plasma + Wayland).

## Como funciona

- O **plugin UXP** (`com.effectpalette.uxp_*.ccx`) roda dentro do Premiere Pro no prefixo Wine do Neutron.
- Como o `neutron-wine 11.10-278` ainda não implementa `Windows.Networking.Sockets.MessageWebSocket` (usado pelo `new WebSocket()` do UXP no Windows), o [`transport.js`](../transport.js) mantém `ws://localhost:58756` como primário (Windows intacto) e **faz fallback automático para HTTP long-poll em `http://localhost:58757`** via `fetch()` (`winhttp.dll`).
- O **companion Python/PySide6** roda **nativamente no Linux** (sem overhead de Wine para a UI) usando:
  - [`companion/neutron_env.py`](../companion/neutron_env.py): descoberta do prefixo ativo do Neutron (`FX_PALETTE_NEUTRON_PREFIX`, `NEUTRON_PREFIX`, `~/.config/collider/config.json`, `~/.local/share/neutron/prefixes.json`, `~/Neutron-Prefixes/Adobe`), localização de `.prfpset` / `.kys` / pasta de instalação do Premiere, tradução Linux → Windows (`C:\users\<user>\Documents\...`), IDs Wayland e settings em `${XDG_CONFIG_HOME:-~/.config}/FX.palette/settings.json` (Windows continua usando `%APPDATA%`).
  - [`companion/uxp_execution_adapter.py`](../companion/uxp_execution_adapter.py): servidor WebSocket (`58756`) + HTTP long-poll (`58757`) com `_HttpClientAdapter` (`QtCore.QObject` com signals `textMessageReceived` / `disconnected`), tradução de caminhos de `.prfpset` e favoritos locais para Wine, e `diagnostics()` reportando o transporte/porta real.
  - **Integração Linux nativa em [`companion/app.py`](../companion/app.py):**
    - Tray nativo `QtWidgets.QSystemTrayIcon` (em vez de `pystray`, que quebra transparência no Plasma Wayland).
    - Autostart XDG (`~/.config/autostart/fxpalette.desktop`).
    - Detecção de `Adobe Premiere Pro.exe` via `/proc/<pid>/cmdline`.
    - Filtro de mutações no `watchdog` (`created`, `modified`, `moved`, `deleted`) evitando loop de releitura do `.prfpset` no `inotify`.
    - `pygetwindow` tratado com segurança fora do Windows.
    - Roteamento automático de `Nest` para `api` (`timeline.createNest`) no Linux.
    - Barra de título única nativa do KDE Plasma (`useCustomTitleBar` oculto fora do Windows) e switch `Apply presets natively` oculto fora do Windows.
    - IPC via `QLocalServer` (`--toggle`, `--open`, `--settings`, `--quit`) para atalhos globais nativos no **KDE Plasma Wayland**.

## Passo a passo

### 1. Instalar o plugin UXP atualizado no Neutron
Copie/instale o pacote `.ccx` atualizado (com `manifest.json` e `transport.js` contendo `http://localhost:58757`) no prefixo:
```bash
neutron plugins install packaging/dist/com.effectpalette.uxp_premierepro.ccx --prefix ~/Neutron-Prefixes/Adobe
```
*(Ou via GUI **Collider**.)*

### 2. Criar ambiente Python com as dependências do companion
```bash
python3 -m venv .venv
.venv/bin/pip install -r companion/requirements.txt
```

### 3. Executar o companion nativo
```bash
./scripts/fxpalette-linux.sh
```
Comandos rápidos:
- `./scripts/fxpalette-linux.sh --toggle`
- `./scripts/fxpalette-linux.sh --settings`
- `./scripts/fxpalette-linux.sh --quit`

### 4. Registrar atalho global no KDE Plasma Wayland (`Ctrl+Space`)
```bash
.venv/bin/python scripts/install_linux_desktop.py --python .venv/bin/python --shortcut "Ctrl+Space" --register-kde-shortcut
```
O script cria `~/.local/share/applications/fxpalette.desktop` e `fxpalette-global-toggle.desktop` apontando para `scripts/fxpalette-linux.sh --toggle` (evitando seguir o symlink `.venv/bin/python` até o Python do sistema), atualiza o `kbuildsycoca6` e registra o atalho ao vivo em `org.kde.kglobalaccel`.

## Host-tested (Premiere Pro 27.0 + `neutron-wine 11.10-278`, KDE Plasma Wayland, 2026-12-30)

- **Conexão & catálogos:** fallback automático HTTP long-poll em `http://localhost:58757`, 491 efeitos, 225 transições, 3.220 presets (via `C:\users\...\Effect Presets and Custom Items.prfpset`), 19/19 atalhos `.kys` lidos.
- **Efeitos de vídeo:** nativos (`Drop Shadow`, `Transform`, `Gaussian Blur`) e third-party (`S_Glow` / Sapphire) com `identityMatchesRequest: True`.
- **Efeitos de áudio:** `Studio Reverb`.
- **Presets `.prfpset`:** `Slide IN UP` com `reconstructEasing: True` (52 keyframes @ 60fps, 0 `skippedParameters`). *(Um preset específico, `Awkward Moment Zoom Out`, falhou no DOM UXP com `The script object is no longer valid`.)*
- **Transições de vídeo:** `Cross Dissolve New` (`Enter` início · `Shift+Enter` fim · `Ctrl+Enter` ambos).
- **Itens genéricos:** `Adjustment Layer` (primeira importação do template `.prproj` mais lenta; reutilização instantânea nas próximas).
- **Nest clips (API):** `FXN-001` (vídeo + áudio renomeados, bin `Nested Clips` criada e arquivado).
- **Ações rápidas:** `removeEffects` e `setIntrinsicParam` (`scale: 150`).
- **UI & desktop:** atalho global `Ctrl+Space` via KDE, tray nativo Qt, Settings com barra de título única KDE e Diagnostics **8/8 verde (`0.58.1`)**.

## Limites conhecidos no Linux

- `native_preset_apply.py` (clipboard XML `PProAE/Exchange/TrackItem` + GDI `BitBlt` no *Paste Attributes*) — exclusivo do Windows por enquanto (no Linux presets usam reconstrução UXP).
- Ações sintetizadas por `SendInput` (Nest nativo, Label / Label group, *Add Tracks…* automático) — aguardam um eventual helper Win32 rodando dentro do prefixo Neutron.
- Detecção de janela em foco (`premiere_is_focused()`) para atalhos customizados exclusivos do Premiere sob Wayland.
- Margin click-through `WS_EX_TRANSPARENT`.
- Transição clicando apenas na ponta vermelha / corte (`[` / `][`): limitação oficial da API UXP (`TrackItemSelection` expõe apenas `getTrackItems()`).
