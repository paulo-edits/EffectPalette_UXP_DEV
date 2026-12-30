# FX.palette Studio Design System

Portable visual language for desktop creative tools, Premiere/After Effects companion apps, and web utilities.
Designed to be **compact, quiet, icon-driven, and free of generic AI-slop defaults**.

---

## 1. Core Principles (Read First)

1. **Compact by default.** Creative tools live on top of dense workspaces. Prefer tight rows (`34px` single-line, `42px` two-line max), crisp `4px / 5px / 8px` corners, and zero wasted vertical chrome.
2. **Zero unnecessary chrome.** Never keep a permanent tab bar, status dot, or reload icon visible if the user rarely needs it. Surface filters/status *only* when active or when something needs attention.
3. **No over-explaining microcopy.** If a control's label already says what it does (*"Interface animations"*, *"Language"*, *"Start with Windows"*), **do not** add a subtitle sentence explaining it. Only show subtitles for dynamic state (counts, paths, errors, status).
4. **No monospace fonts.** Pair **Cal Sans** (display/titles/search input) with **Google Sans Flex** (body/labels/subtitles/keycaps). Keep the entire interface in one cohesive geometric sans-serif family.
5. **Subtle semantic color, never neon slop.** Neutral obsidian surfaces (`#101114` / `#15161A`) carry the UI; color appears only in crisp `22×22` tinted icon tiles, subtle `14%` selection fills, and a `2.5px` left selection bar.
6. **Short, fluid motion (`90–130ms`).** Fast enough to feel instant under keyboard repeat, smooth enough to track spatial changes (`OutCubic` / `OutQuint`).

---

## 2. Color Tokens

| Role | Token | Hex | Usage |
|---|---|---|---|
| Base Surface | `surface` | `#101114` | Main window & floating palette background |
| Raised Surface | `surfaceRaised` | `#15161A` | Title bar, settings group cards, inputs |
| Overlay Surface | `surfaceOverlay` | `#1D1F26` | Hover fills, active secondary controls |
| Default Border | `border` | `#262831` | Outer shell, buttons, inputs, keycaps |
| Subtle Border | `borderSubtle` | `#1D1F26` | Card outlines, inset `1px` row dividers |
| Primary Text | `text` | `#F2F4F7` | Headings, selected row titles, active labels |
| Secondary Text | `textSecondary` | `#DDE1E8` | Unselected list item titles |
| Muted Text | `textMuted` | `#8E94A0` | Group titles, inactive nav tabs, selected subtitles |
| Faint Text | `textFaint` | `#5E6470` | Placeholders, unselected subtitles, metadata |
| Primary Accent | `accent` | `#38BDF8` | Primary CTAs, active switches, focus rings |
| Success | `success` | `#34D399` | Healthy indicators, apply success |
| Warning | `warning` | `#FBBF24` | Attention needed, non-fatal warnings |
| Danger | `danger` | `#F87171` | Destructive hover, inline errors |

### Semantic Category Colors (for icons & selection highlights)
- **Video FX**: `#38BDF8` (sky) · 4-point sparkle icon
- **Audio FX**: `#34D399` (emerald) · equalizer bars icon
- **Transitions**: `#FB923C` (orange) · overlapping frames icon
- **Presets**: `#FBBF24` (amber) · sliders icon
- **Favorites**: `#F472B6` (rose/pink) · star icon
- **New / Utility**: `#2DD4BF` (teal) · stacked layers icon
- **Project — Video**: `#60A5FA` (blue) · film frame icon
- **Project — Sequence / Nest**: `#4ADE80` (green) · staggered timeline tracks icon
- **Project — Audio**: `#2DD4BF` (teal) · equalizer bars icon
- **Project — Image / Graphic**: `#C084FC` (lavender) · photo frame icon
- **Project — MOGRT / AE**: `#F59E0B` (amber) · stacked layers icon

---

## 3. Typography

- **Display (`Cal Sans`)**:
  - Search input (`15px`), list item titles (`13px`), brand title (`14px`), section headers (`18px`), active navigation tab (`12px`).
  - Bundle `CalSans-Regular.ttf` locally so it works offline.
- **Body & UI (`Google Sans Flex`)**:
  - Setting labels (`12px`, Medium), subtitles & metadata (`11px`, Regular), buttons (`12px`, DemiBold), keycaps (`11px`, Medium), group titles (`11px`, DemiBold).
  - Bundle `GoogleSansFlex-Regular.ttf` and `GoogleSansFlex-Medium.ttf`.
- **Rule**: Never mix in monospace (`Consolas`, `Cascadia Mono`, `JetBrains Mono`) for keycaps, badges, or counters.

---

## 4. Radii, Spacing & Layout

- **Radii** (tight & crisp — never full-pill, never harsh `0px`):
  - `radiusSm: 4px` — icon tiles, switches, keycaps, filter chips
  - `radiusMd: 5px` — result rows, buttons, inputs, nav tabs
  - `radiusLg: 8px` — floating palette shell, settings cards, modals
- **Spacing**: `4 / 6 / 10 / 14 / 20px`
- **Floating Command Palette**:
  - Hugs actual item count (`min(maxHeight, count * rowHeight + padding)` — never leaves dead black space below short lists).
  - Pure search bar: `15px` magnifier icon + optional inline active-filter chip (`[Video ×]` only when filtered) + `Cal Sans` input.
  - Inline prompts (like Nest / Color Matte) hide the result list completely while open.
- **Settings / Preferences Window**:
  - Compact top horizontal icon navigation bar (`38px`) — **no bulky left sidebar**.
  - Centered content column capped at **`max-width: 680px`** so labels and controls never drift apart on wide monitors.
  - Logical groups wrapped in titled `Card` containers (`#15161A`, `1px` `#1D1F26` border, `8px` radius, `14px` horizontal padding) with `1px` inset hairline dividers between rows.
  - Diagnostics/status lists: compact `36px` 1-line rows when healthy (no repeated "Ready" subtitles; subtle ghost action links); expand to amber warning text only when unhealthy.

---

## 5. Component Recipes

- **Result Row Selection**:
  - Background: item accent at `14%` opacity
  - Border: `1px` item accent at `42%` opacity
  - Left accent bar: `2.5px` wide, inset `5px` top/bottom, solid item accent
  - Icon tile: `22×22`, `4px` radius, item accent at `12%` (idle) / `22%` (selected), `14×14` crisp geometric stroke icon (`1.4px` stroke)
- **Primary Button**: solid `#38BDF8` fill, `#0B0C0F` DemiBold text, `28px` height, `5px` radius.
- **Secondary Button**: `#15161A` fill, `1px` `#262831` border, `#F2F4F7` text, `28px` height, `5px` radius.
- **Switch**: `34×18`, `4px` radius track, `12×12` (`2px` radius) thumb, `#38BDF8` when on with `#0B0C0F` thumb.
- **Keycap**: `22px` height, `4px` radius, `#15161A` fill, `1px` `#262831` border, `Google Sans Flex` `11px` Medium.

---

## 6. How to Reuse in Other Projects

- **Web / React / Tailwind / Electron / UXP**: copy `design-system/tokens.css`, `design-system/tokens.json`, and the font files from `companion/assets/fonts/`.
- **Qt / QML**: copy `companion/qml/Theme.qml` + the fonts in `companion/assets/fonts/`.
- **With any AI coding agent**: copy `design-system/DESIGN_SYSTEM.md` into the new repo and reference it in your prompt: *"Follow `design-system/DESIGN_SYSTEM.md` strictly for all UI, colors, typography, spacing, and copy."*
