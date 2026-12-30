# FX.palette — Plano de Suporte ao After Effects (UXP)

- **Data da análise:** 2026-12-17
- **Status:** Em espera — **decisão de aguardar o UXP sair em release oficial (GA) no After Effects** antes de iniciar a implementação.
- **Princípio do projeto:** Oficial-UXP-only (sem CEP, sem ExtendScript, sem fallbacks não oficiais) e nenhuma capacidade considerada concluída sem teste real no host.

---

## 1. Estado do UXP no After Effects (snapshot Dezembro 2026)

- **Public Beta:** Lançado em novembro de 2026 (After Effects Beta 27.1+, UXP 9.4/9.5, UDT 2.4+ com template `ae-quick-starter`).
- **Roadmap Adobe:**
  - **~Meio de 2027 (alvo):** General Availability (GA) no After Effects Release.
  - **Dezembro de 2028:** CEP desativado por padrão e Exchange encerra novas submissões CEP.
  - **Dezembro de 2029:** Remoção definitiva do CEP.
- **API base:** `require("aftereffects")` (`aftereffects.app`), `manifestVersion: 5`, `"host": { "app": "aftereffects", "minVersion": "..." }`.
- **Atenção ao AE 27+:** Vários efeitos nativos antigos foram renomeados com sufixo `(Legacy)` no `displayName` — toda aplicação e indexação deve usar **`matchName`**, nunca o nome exibido.

### Checklist obrigatório de validação no host (Fase 0 quando sair o GA)
Antes de construir o adaptador completo, validar em um After Effects Release real:
1. **Plugin headless sem painel:** `entrypoints.setup({ plugin: { create() ... } })` (sem `panels`) executa automaticamente ao abrir o AE.
2. **WebSocket outbound:** `new WebSocket("ws://localhost:58756")` conecta de forma estável com `requiredPermissions.network.domains`.
3. **Catálogo de efeitos:** `app.effects` retorna `displayName`, `matchName` e `category` de efeitos nativos e third-party.
4. **Aplicação de presets `.ffx`:** `layer.applyPreset(file)` existe no DOM UXP e funciona com curvas, expressions e parâmetros opacos.
5. **Escrita de DOM e Undo:** `app.beginUndoGroup()` / `endUndoGroup()`, `ADBE Effect Parade`, `addSolid`, `layer.adjustmentLayer`, `layer.label`, `comp.layers.precompose()` e `localFileSystem: "fullAccess"`.

---

## 2. Arquitetura Multi-Host (o que já está pronto vs. o que muda)

A arquitetura atual do `FX.palette` já resolve a maior parte do trabalho porque a UI e o motor de busca vivem fora do aplicativo Adobe:

### Já reaproveitável (~80% do produto)
- **Companion (`companion/`):** UI QML (`companion/qml/`), busca indexada, frecency (`frecency.py`), pins, aliases, macros/combos (`combos.py`), hotkeys globais, view-models (`palette_view_models.py`, `settings_view_models.py`) e controle de janela (`window_control.py`).
- **Transporte e contrato de ações:** `transport.js` e `execution-adapter.js` (JSON `{ schemaVersion, type, requestId, payload }` sobre WebSocket localhost).

### Adaptações necessárias para multi-host
1. **Conexões simultâneas por host (`companion/uxp_execution_adapter.py` + `transport.js`):**
   - Evoluir o handshake para `{ type: "hello", schemaVersion: 1, token, host: "premierepro" | "aftereffects" }`.
   - Manter conexões simultâneas indexadas por `host` (usuários frequentemente usam Premiere + After Effects abertos juntos via Dynamic Link), enviando `superseded` apenas para outra instância do **mesmo host**.
2. **Detecção do host em foco (`companion/app.py`):**
   - Detectar se a janela em foco é `Adobe Premiere Pro.exe` ou `AfterFX.exe` para escolher automaticamente o catálogo, atalhos contextuais e destino dos comandos.
3. **Separação de dados por host:**
   - Catálogos em `companion/data/premiere/` e `companion/data/aftereffects/`.
   - Escopo de `host` em aliases, shortcuts, pins, frecency e macros/combos.
   - Diagnósticos separados por host (ex.: `.kys` continua exclusivo do Premiere).
4. **Divisão do plugin UXP:**
   - Compartilhar `transport.js` e `execution-adapter.js`; separar os handlers em `hosts/premiere.js` e `hosts/aftereffects.js`.
   - Gerar **dois pacotes `.ccx` distintos** no build/release (um para `premierepro` e outro para `aftereffects`).

---

## 3. Mapa de Portabilidade (Premiere Pro → After Effects)

| Recurso atual (Premiere Pro) | Equivalente no After Effects (UXP) | Observações |
|---|---|---|
| **Efeitos de Vídeo e Áudio** | `app.effects` + `layer.property("ADBE Effect Parade").addProperty(matchName)` | Mais simples: catálogo único com `displayName`, `matchName` e `category`. |
| **Presets de Efeito (`.prfpset`)** | Animation Presets **`.ffx`** via `layer.applyPreset(file)` | Muito mais simples que no Premiere (sem reconstrução manual de easing e sem limitação de parâmetros opacos), desde que `applyPreset` exista no UXP GA. |
| **Itens Genéricos** (*Adjustment Layer, Black Video, etc.*) | `comp.layers.addSolid(rgb, name, w, h, par, dur)` e `layer.adjustmentLayer = true` | Nativo via API — dispensa `template_project.prproj` e suporta Solid de qualquer cor. |
| **Nest clips** | **Pre-compose** via `comp.layers.precompose(indices, name, moveAllAttributes)` | 100% via API, com codinome (ex.: `FXP-NNN`) e organização automática em pasta no Project, sem sintetizar tecla `.kys`. |
| **Labels (cores)** | `layer.label = 1..16` | 100% via API — dispensa `.kys` e Win32 keystroke. |
| **Project Items & Favoritos** | Listar `app.project.items` e inserir via `comp.layers.add(item)`; favoritos locais via `app.project.importFile()` | Fluxo equivalente ao do Premiere. |
| **Ações Rápidas** (*Remove Effects, Opacity, Scale, Rotation, Reset*) | `ADBE Effect Parade` e `ADBE Transform Group` | 100% via API. |
| **Macros (Combos)** | Mesmo motor em `companion/combos.py` | Funciona direto; no AE todos os passos podem entrar num único `beginUndoGroup`. |
| **Transições de Vídeo** | Não se aplica diretamente | AE não usa transições de corte NLE; coberto por presets `.ffx` e efeitos de transição. |

---

## 4. Funcionalidades Exclusivas do After Effects

Recursos de alta frequência em motion design que encaixam naturalmente na paleta (`Ctrl+Space`):

### Tier 1 — Alto impacto imediato
1. **Criação instantânea de Layers nativos:**
   - `Null Object`, `Adjustment Layer`, `Solid` (com cor rápida, ex.: `solid #000`, `solid white`), `Text Layer`, `Shape Layer`, `Camera` (1-node / 2-node), `Light` (Point / Spot / Parallel / Ambient).
   - Ação composta: `Null (Parent selected)` — cria Null centralizado e já faz parent das layers selecionadas.
2. **Blending Modes & Switches pela busca:**
   - Trocar Blending Mode digitando `screen`, `add`, `multiply`, `overlay`, `stencil alpha`, etc.
   - Toggles rápidos: `3D Layer`, `Motion Blur`, `Collapse Transformations`, `Shy`, `Guide Layer`, `Solo`, `Lock`, `Adjustment`.
3. **Biblioteca de Expressions (presets + snippets do usuário):**
   - Aplicar direto na propriedade selecionada: `wiggle(2, 30)` (com suporte a argumentos, ex.: `/wiggle 4 20`), `loopOut("cycle")`, `loopOut("pingpong")`, `overshoot / bounce`, `posterizeTime(12)`, `time * 100`, `valueAtTime` delay.
   - Permitir salvar expressions customizadas nos Settings (no mesmo molde de Aliases/Macros).
4. **Anchor Point & Alinhamento rápido:**
   - `Center Anchor Point` (e grade de 9 posições no bounding box do conteúdo).
   - `Center in Comp`, `Fit to Comp`, `Fit to Comp Width`, `Fit to Comp Height`.

### Tier 2 — Produtividade avançada de Motion Design
5. **Keyframe Easing & Timing:**
   - `Easy Ease`, `Ease In`, `Ease Out`, `Linear`, `Hold` e curvas pré-definidas (*Snappy*, *Smooth*, *Expo Out*) via `setTemporalEaseAtKey`.
   - `Stagger layers` (ex.: `stagger 2f`) e `Sequence layers`.
6. **Shape Layer Operators & Text Animators:**
   - Shape Layers: `Trim Paths`, `Repeater`, `Wiggle Paths`, `Round Corners`, `Merge Paths`, `Zig Zag`.
   - Text Layers: animators prontos (*Fade Up Characters*, *Slide In Words*, *Tracking*, *Scale Pop*).
7. **Layer Styles rápidos:**
   - `Drop Shadow`, `Outer Glow`, `Inner Glow`, `Stroke`, `Color Overlay`, `Gradient Overlay`, `Bevel and Emboss`.
8. **Utilidades de Comp & Projeto:**
   - `Trim Comp to Work Area`, `Split Layer`, `Freeze Frame`, `Enable Time Remapping`, `Time-Reverse Layer`, `Create Shapes from Vector Layer`, `Organize Project` (auto-organizar pastas Footage/Comps/Solids/Audio), `Send to Render Queue`.

---

## 5. Roteiro sugerido quando o AE UXP sair em GA

1. **Fase 0 — Probe no AE Release:** Validar os 5 itens da Seção 1 e registrar evidências em `CAPABILITY_MATRIX_AE.md`.
2. **Fase 1 — Multi-Host no Companion:** Handshake por `host`, roteamento por processo em foco (`Adobe Premiere Pro.exe` vs `AfterFX.exe`) e separação de catálogos/configurações por host.
3. **Fase 2 — MVP After Effects:** Efeitos + `.ffx` + Criar Layers + Pre-compose + Labels + Transform + Remove Effects + Macros.
4. **Fase 3 — Exclusivos AE:** Blending Modes/Switches → Anchor Point/Alinhamento → Biblioteca de Expressions → Keyframe Easing & Shape/Text Operators.

### Boas práticas enquanto evoluímos o Premiere
- Manter UI QML, busca, frecency, aliases e macros livres de acoplamento direto ao Premiere.
- Manter todas as operações host-side atrás do contrato serializável `{ schemaVersion, type, requestId, payload }`.
