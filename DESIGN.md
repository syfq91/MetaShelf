---
name: MetaShelf
description: Dense, calm, four-pane catalog desk for self-hosted media metadata and sidecar management.
colors:
  archival-indigo: "#605dff"
  archival-indigo-content: "#ffffff"
  canvas-dark: "#191e24"
  surface-dark: "#1d232a"
  rail-dark: "#15191e"
  ink-dark: "#ecf9ff"
  canvas-light: "#f8f8f8"
  surface-light: "#ffffff"
  rail-light: "#eeeeee"
  ink-light: "#18181b"
  state-complete: "#00d390"
  state-matched: "#00bafe"
  state-dirty: "#fcb700"
  state-error: "#ff637d"
typography:
  page-title:
    fontFamily: "ui-sans-serif, system-ui, -apple-system, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 700
    lineHeight: 1.33
    letterSpacing: "0em"
  detail-title:
    fontFamily: "ui-sans-serif, system-ui, -apple-system, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 700
    lineHeight: 1.4
    letterSpacing: "0em"
  section-title:
    fontFamily: "ui-sans-serif, system-ui, -apple-system, sans-serif"
    fontSize: "1.125rem"
    fontWeight: 600
    lineHeight: 1.45
    letterSpacing: "0em"
  body:
    fontFamily: "ui-sans-serif, system-ui, -apple-system, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.43
    letterSpacing: "0em"
  control-label:
    fontFamily: "ui-sans-serif, system-ui, -apple-system, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 500
    lineHeight: 1.33
    letterSpacing: "0em"
  rail-label:
    fontFamily: "ui-sans-serif, system-ui, -apple-system, sans-serif"
    fontSize: "0.6875rem"
    fontWeight: 500
    lineHeight: 1.2
    letterSpacing: "0em"
  micro-meta:
    fontFamily: "ui-sans-serif, system-ui, -apple-system, sans-serif"
    fontSize: "0.625rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  path-mono:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.33
    letterSpacing: "0em"
rounded:
  field: "0.25rem"
  box: "0.5rem"
  brand-mark: "14px"
  pill: "9999px"
spacing:
  micro: "0.25rem"
  compact: "0.5rem"
  pane-sm: "0.625rem"
  pane-md: "0.75rem"
  pane-lg: "1rem"
  rail-width: "5rem"
  rail-width-sm: "6rem"
  list-width-lg: "20rem"
  list-width-xl: "24rem"
  artwork-width-lg: "16rem"
  artwork-width-xl: "18rem"
components:
  button-primary:
    backgroundColor: "{colors.archival-indigo}"
    textColor: "{colors.archival-indigo-content}"
    typography: "{typography.control-label}"
    rounded: "{rounded.field}"
    padding: "0.25rem 0.5rem"
    height: "1.5rem"
  button-primary-hover:
    backgroundColor: "#4f4ce6"
    textColor: "{colors.archival-indigo-content}"
  button-success:
    backgroundColor: "{colors.state-complete}"
    textColor: "#042f1f"
    typography: "{typography.control-label}"
    rounded: "{rounded.field}"
    padding: "0.25rem 0.5rem"
    height: "1.5rem"
  button-outline:
    backgroundColor: "transparent"
    textColor: "{colors.ink-dark}"
    typography: "{typography.control-label}"
    rounded: "{rounded.field}"
    padding: "0.25rem 0.5rem"
    height: "1.5rem"
  rail-item-active:
    backgroundColor: "{colors.archival-indigo}"
    textColor: "{colors.archival-indigo-content}"
    typography: "{typography.rail-label}"
    rounded: "{rounded.box}"
    padding: "0.5rem 0.25rem"
  input-field:
    backgroundColor: "{colors.surface-dark}"
    textColor: "{colors.ink-dark}"
    typography: "{typography.body}"
    rounded: "{rounded.field}"
    padding: "0.25rem 0.75rem"
    height: "2rem"
  badge-state:
    backgroundColor: "{colors.state-matched}"
    textColor: "#042230"
    typography: "{typography.micro-meta}"
    rounded: "{rounded.field}"
    padding: "0.125rem 0.375rem"
---

# Design System: MetaShelf

## Overview

**Creative North Star: "The Archivist's Workbench"**

MetaShelf is a calm, utilitarian, desktop-native metadata desk built for inspecting, matching, and writing standard sidecar files without distracting from the media itself. It uses a MediaElch-inspired four-column layout powered by stock DaisyUI 5 themes (`dark` as the runtime default, toggled cleanly to `light` and persisted in `localStorage`) and zero decorative chrome—no marketing banners, no decorative gradients, and no SPA bloat.

Visual hierarchy comes from disciplined tonal stepping (`base-300` rail, `base-200` shell, `base-100` active panes) and hairline borders rather than drop shadows or card nesting. Semantic color is reserved strictly for primary actions, active navigation/selection, and item/artwork state signaling so poster and fanart previews remain the visual focal point.

**Key Characteristics:**
- **Four-pane desktop cadence:** Fixed left category rail, filterable folder/item list, tabbed metadata editor, and dedicated artwork preview column.
- **Dual-theme parity via DaisyUI 5:** Runtime default is `dark` (`data-theme="dark"`), switchable to `light` through semantic `base-*` and role tokens (`primary`, `success`, `info`, `warning`, `error`).
- **Compact, keyboard-ready controls:** Extra-small toolbar buttons (`btn-xs`), small form controls (`input-sm`, `select-sm`), arrow-key list navigation, and `Ctrl/Cmd+S` save binding.
- **Plain-spoken filesystem transparency:** Relative paths render in monospace, missing artwork degrades to quiet muted slots, and item states (`complete`, `matched`, `dirty`, `error`) read at a glance.

## Colors

The palette pairs stock DaisyUI 5 neutral surfaces with a single indigo-violet accent (`#605dff` pinned in `favicon.svg` and DaisyUI `primary`) plus semantic state colors for metadata lifecycle badges. Because `src/metashelf/web/static/input.css` imports stock DaisyUI 5 (`themes: light --default, dark --prefersdark;`) without custom overrides, theme values follow DaisyUI 5's built-in roles.

### Primary
- **Archival Indigo** (`#605dff` / DaisyUI `primary`): Active left-rail navigation item, active list-row left border indicator (`border-l-4 border-primary`), active filter chip, primary buttons (`Search Online`, `Run`, `Apply Edits`, `Add Library`), and the `MS` favicon/brand badge.
- **Crisp White** (`#ffffff` / DaisyUI `primary-content`): Foreground text and icons on Archival Indigo surfaces.

### Neutral
- **Workbench Slate** (`#191e24` dark / `#f8f8f8` light; DaisyUI `base-200`): Outer document body, hover states on rows and rail links, and subtle nested group backgrounds (`bg-base-200/30`).
- **Pane Surface** (`#1d232a` dark / `#ffffff` light; DaisyUI `base-100`): Top toolbar, filterable list pane, detail editor pane, welcome/settings cards, and artwork frames.
- **Index Rail Ground** (`#15191e` dark / `#eeeeee` light; DaisyUI `base-300`): Left category rail background, hairline pane dividers (`border-base-300`), and subtle separators.
- **Primary Ink** (`#ecf9ff` dark / `#18181b` light; DaisyUI `base-content`): Default readable text, muted via Tailwind opacity steps (`opacity-80` subtitles, `opacity-70` form labels, `opacity-60` metadata/paths, `opacity-50` version tag, `opacity-40` empty placeholders).

### Semantic State Roles
- **Sidecar Complete** (`#00d390` / DaisyUI `success`): `Save` action buttons, `Apply Selected` in scrape modals, `complete` item state badges, and present artwork indicators (`P`, `F`).
- **Matched Info** (`#00bafe` / DaisyUI `info`): `matched` item state badges, active background job counts, and transient info banners inside detail panes.
- **Dirty Warning** (`#fcb700` / DaisyUI `warning`): `dirty` item state badges indicating unsaved edits awaiting sidecar write.
- **Error Rose** (`#ff637d` / DaisyUI `error`): `error` item state badges, validation/scrape failure alerts, and failed HTMX request toasts.

**The Single-Accent Chrome Rule.** Reserve Archival Indigo strictly for the active rail destination, selected list row edge, active filter chip, and the single primary action per view; never apply it to passive headings or borders.

**The State-Only Color Rule.** Success, info, warning, and error hues indicate real operational state (`complete`, `matched`, `dirty`, `error`, active job count, or `Save` confirmation) and are never used decoratively.

## Typography

**System Sans & System Monospace:** MetaShelf loads zero external web fonts; it uses the platform system sans-serif stack (`ui-sans-serif, system-ui, -apple-system, sans-serif`) for UI and metadata editing, and the platform monospace stack (`ui-monospace, SFMono-Regular, Menlo, monospace`) for filesystem relative paths (`item.rel_path`). This keeps the self-hosted container fast, offline-safe, and desktop-native.

### Hierarchy
- **Page Title** (700, `1.5rem` / `24px`, line-height `1.33`): Top-level headings on Welcome, Jobs, and Settings pages (`text-2xl font-bold`).
- **Detail Title** (700, `1.25rem` / `20px`, line-height `1.4`): Selected media item title in the detail header (`text-xl font-bold truncate`), paired with year in muted `1.125rem` (`text-lg opacity-60`).
- **Section Title** (600, `1.125rem` / `18px`, line-height `1.45`): Settings card titles (`card-title text-lg`) and scrape modal heading (`font-bold text-lg`).
- **Body** (400, `0.875rem` / `14px`, line-height `1.43`): Default text in folder group headers (`font-semibold text-sm`), list item titles (`font-medium text-sm`), alerts, taglines, and welcome copy.
- **Control & Form Label** (500, `0.75rem` / `12px`, line-height `1.33`): Pane headings, sort/batch controls, field labels (`text-xs opacity-70`), badges, and empty-state hints.
- **Rail Label** (500, `0.6875rem` / `11px`, line-height `1.2`): Left navigation link captions (`text-[11px] font-medium`).
- **Micro Meta** (700, `0.625rem` / `10px`, line-height `1.2`, tracking `-0.025em`): Brand wordmark under `MS` badge and version readout in the rail footer.
- **Path Mono** (400, `0.75rem` / `12px`, line-height `1.33`, monospace): Relative file paths under the detail title so directory nesting and extensions stay unambiguous.

## Layout

MetaShelf uses a full-viewport (`h-screen overflow-hidden`) shell divided into a fixed left category rail and a right flex column containing the top toolbar and workspace:

- **Column 1 — Left Category Rail:** Fixed `5rem` (`w-20`, `80px`) on mobile, `6rem` (`sm:w-24`, `96px`) from `640px` upward; vertically scrollable with `py-2 px-1.5` padding, brand mark and five media links at top, `Jobs`, `Settings`, and version footer separated by `border-t border-base-content/10`.
- **Top Toolbar:** Minimum height `3rem` (`min-h-12`, `48px`), `px-3 py-1`, flex-wrapped on narrow viewports and single-row (`sm:flex-nowrap`) at `>=640px`; contextual item actions on the left, global/section filter input (`w-44 md:w-56`), Jobs indicator, and Theme toggle on the right.
- **Column 2 — Filterable Item List:** Full-width `45vh` stacked pane below `1024px` (`lg`), switching to a fixed `20rem` (`lg:w-80`, `320px`) or `24rem` (`xl:w-96`, `384px`) column with collapsible folder groups, infinite-scroll/load-more footer button, and pinned bottom batch-action bar (`Save NFO` / `Auto-match`, `Dry-run`, `Run`).
- **Column 3 — Detail Editor:** Fluid `flex-1 min-w-0` scrollable column with `p-4 space-y-4`, sticky-free header containing title/path/state/actions, bordered tab strip (`Info`, `Artwork`, `Files`, `Subtitles`), and 1–2 column responsive form grids (`grid-cols-1 md:grid-cols-2 gap-3`).
- **Column 4 — Artwork Column:** Stacks below the detail editor below `1024px`, switching to `16rem` (`lg:w-64`, `256px`) or `18rem` (`xl:w-72`, `288px`) on desktop with `aspect-[2/3]` poster frame and optional `aspect-video` fanart frame.
- **Utility Pages (Welcome, Jobs, Settings):** Centered single-column containers (`max-w-3xl` for Welcome, `max-w-5xl` for Jobs and Settings) inside `p-4 overflow-auto`.
- **Breakpoints:** Standard Tailwind defaults — `sm` (`640px`), `md` (`768px`), `lg` (`1024px`, two-to-four-pane split), `xl` (`1280px`, wider list and artwork columns).

## Elevation & Depth

MetaShelf uses **flat tonal layering with hairline borders**. Depth comes from surface stepping between `base-300` (rail), `base-200` (outer shell/hover), and `base-100` (toolbar, panes, inputs, cards) rather than stacked shadows.

### Shadow Vocabulary
- **Flat Pane (default):** No shadow (`none`); separated strictly by `1px` `border-base-300` hairline borders.
- **Quiet Card (`shadow-sm`):** Subtle lift (`0 1px 2px 0 rgb(0 0 0 / 0.05)`) used exclusively on standalone Welcome and Settings cards.
- **Floating Toast (`shadow-lg`):** Elevated notification shadow (`0 10px 15px -3px rgb(0 0 0 / 0.1), 0 4px 6px -4px rgb(0 0 0 / 0.1)`) reserved strictly for ephemeral `aria-live` toast alerts anchored bottom-right (`toast toast-end z-50`).

**The Border-Before-Shadow Rule.** Structural panes, list groups, artwork frames, and form sections use `1px` `border-base-300` dividers; reserve `shadow-lg` strictly for transient overlays and toasts.

## Shapes

- **Compact Controls (`0.25rem` / `4px`):** Standard DaisyUI small inputs, buttons, badges, selects, and textareas.
- **Boxes & Artwork Frames (`0.5rem` / `8px`, `rounded-box`):** Left-rail navigation buttons, poster/fanart containers, cards, and scrape modals.
- **Brand Mark (`14px` on `64×64` viewBox):** Squircle geometry in `favicon.svg` representing the `MS` monogram.
- **Selection & Indicator Edges:** Left-edge `4px` solid bar (`border-l-4 border-primary`) marks the active item row inside expanded folder groups without shifting text dramatically relative to `pl-8` indentation.
- **Hairline Dividers:** `1px` `border-base-300` between panes and `divide-y divide-base-200` between folder groups.

## Components

### Left Category Rail
Vertical icon-and-label navigation anchoring all five media types plus Jobs and Settings.
- **Anatomy:** Full-width stacked anchor (`py-2 px-1 rounded-box`), `20px` outline SVG icon (`stroke-width="1.75"`), `11px` label, and `badge-xs` count pill.
- **States:** Active item fills with Archival Indigo (`bg-primary text-primary-content`) and `badge-neutral` count; inactive items use `text-base-content/80` with `badge-ghost` count and shift to `bg-base-200` on hover.

### Top Toolbar & Actions
Single-line workbench action bar perched above Columns 2–4.
- **Anatomy:** Extra-small buttons (`btn-xs`, `24px` height) for `Search Online` (`btn-primary`), `Save` (`btn-success`), and `Revert` (`btn-outline`) paired on the right with a compact bordered search input (`input-xs`), `Jobs` link button with optional `badge-info` active count, and `Theme` toggle button.
- **States:** Buttons delegate to the active detail pane via `triggerDetailAction(selector)`; focus and hover inherit DaisyUI 5 theme states.

### Collapsible Folder Group & Item Row
Two-level browse tree used inside the 2nd column list pane.
- **Folder Row:** `px-3 py-2`, `20px` chevron toggle button (`▸`/`▾`, `aria-expanded`), bold `14px` truncated folder name, muted `12px` item count; hovers to `bg-base-200`.
- **Item Row:** `pl-8 pr-3 py-2`, `checkbox-xs` multi-select box (click stops propagation), truncated `14px` title, muted year + `badge-xs` state chip, and right-aligned `P`/`F` artwork presence badges (`badge-success` when present, `badge-ghost opacity-40` when absent).
- **States:** Selected row applies `bg-base-200 border-l-4 border-primary`; supports `tabindex="0"` and ArrowUp/ArrowDown keyboard navigation.

### Filter Chips & Batch Bar
Compact list header and footer controls framing the browse pane.
- **Chips:** Wrapping row of `badge-sm` links (`All`, `Unmatched`, `Missing Artwork`, `Dirty`); active chip uses `badge-primary`, inactive uses `badge-ghost`.
- **Batch Footer:** `p-2 border-t border-base-300` flex row with full-flex action `<select>` (`select-xs`), `Dry-run` (`btn-xs btn-outline`), and `Run` (`btn-xs btn-primary`) posting via HTMX into `#batch-preview-box`.

### Detail Tabs & Metadata Form
Tabbed workbench panel inside Column 3.
- **Tabs:** DaisyUI `tabs-bordered` (`Info`, `Artwork`, `Files`, `Subtitles`) switching `#movie-detail-pane` via HTMX; active tab uses `tab-active`.
- **Inputs:** Stacked `12px` label (`opacity-70`) over `input-bordered input-sm` (`32px` height) or `textarea-bordered textarea-sm` arranged in `grid-cols-1 md:grid-cols-2 gap-3` (with `grid-cols-3 gap-2` for compact triplets like Year / Runtime / MPAA).

### Artwork Preview Frames
Right-rail visual confirmation of sidecar imagery.
- **Anatomy:** `aspect-[2/3]` poster box (always shown; empty state reads `No Poster` in `text-xs opacity-40`) and optional `aspect-video` fanart box, framed with `rounded-box overflow-hidden border border-base-300 bg-base-200` and `object-cover`.

### Scrape Modal
Centered DaisyUI `<dialog class="modal modal-open">` (`max-w-3xl`) injected into `#modal-container`.
- **Anatomy:** Title + circular ghost close button (`btn-sm btn-circle btn-ghost`), Title/Year search form, scrollable candidate list (`max-h-80 overflow-y-auto`), and field-selection checkbox grid (`grid-cols-2 sm:grid-cols-4`) ending with `Apply Selected` (`btn-success btn-sm`).

### Settings Cards & Toast Container
Standard operational containers for configuration and transient feedback.
- **Cards:** `card bg-base-100 border border-base-300 shadow-sm` inside `max-w-5xl` container with `join` input+Browse button pattern for root path picking and inline masked password fields for provider API keys.
- **Toasts:** `#toast-container` (`toast toast-end z-50`, `aria-live="polite"`, `role="status"`) rendering `alert alert-<level> text-sm shadow-lg` auto-dismissed after `5000ms`.

## Do's and Don'ts

### Do:
- **Do** preserve the four-column workbench rhythm (`w-20 sm:w-24` rail, `lg:w-80 xl:w-96` list, fluid detail editor, `lg:w-64 xl:w-72` artwork rail) on media library screens.
- **Do** rely on DaisyUI 5 semantic surface tokens (`base-100`, `base-200`, `base-300`, `base-content`) so both `dark` and `light` themes remain balanced with zero hardcoded hex values in templates.
- **Do** display filesystem relative paths in monospace (`font-mono text-xs opacity-60`) and keep media state badges (`complete`, `matched`, `dirty`, `error`) wired strictly to semantic roles.
- **Do** maintain compact control sizing (`btn-xs` in toolbars/rows/batch bars, `btn-sm` and `input-sm` in forms/modals) for dense desktop inspection.
- **Do** keep accessibility hooks intact: `aria-label` on nav/controls, `aria-expanded` on folder toggles, `tabindex="0"` + ArrowUp/ArrowDown navigation on list rows, `Ctrl/Cmd+S` save shortcut, skip link, and `aria-live="polite"` toast container.

### Don't:
- **Don't** add decorative gradients, hero banners, marketing sections, or glassmorphic effects to operational workbench screens.
- **Don't** stack drop shadows across panes or list groups; keep `shadow-sm` strictly on Welcome/Settings cards and `shadow-lg` strictly on floating toast alerts.
- **Don't** introduce external web fonts or CDN assets that break offline self-hosted Docker deployments.
- **Don't** hardcode dark-only or light-only hex colors in Jinja templates or add custom inline `style` attributes when a DaisyUI 5 token exists.
- **Don't** hide destructive or bulk actions from dry-run preview; always pair batch `Run` with `Dry-run` inside the list footer.
