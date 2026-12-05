---
name: SyncPulse AI
colors:
  surface: '#0c141f'
  surface-dim: '#0c141f'
  surface-bright: '#323947'
  surface-container-lowest: '#070e1a'
  surface-container-low: '#151c28'
  surface-container: '#19202c'
  surface-container-high: '#232a37'
  surface-container-highest: '#2e3542'
  on-surface: '#dce2f4'
  on-surface-variant: '#cbc3d7'
  inverse-surface: '#dce2f4'
  inverse-on-surface: '#2a313d'
  outline: '#958ea0'
  outline-variant: '#494454'
  surface-tint: '#d0bcff'
  primary: '#d0bcff'
  on-primary: '#3c0091'
  primary-container: '#a078ff'
  on-primary-container: '#340080'
  inverse-primary: '#6d3bd7'
  secondary: '#4edea3'
  on-secondary: '#003824'
  secondary-container: '#00a572'
  on-secondary-container: '#00311f'
  tertiary: '#ffb95f'
  on-tertiary: '#472a00'
  tertiary-container: '#ca8100'
  on-tertiary-container: '#3e2400'
  error: '#ffb4ab'
  on-error: '#690005'
  error-container: '#93000a'
  on-error-container: '#ffdad6'
  primary-fixed: '#e9ddff'
  primary-fixed-dim: '#d0bcff'
  on-primary-fixed: '#23005c'
  on-primary-fixed-variant: '#5516be'
  secondary-fixed: '#6ffbbe'
  secondary-fixed-dim: '#4edea3'
  on-secondary-fixed: '#002113'
  on-secondary-fixed-variant: '#005236'
  tertiary-fixed: '#ffddb8'
  tertiary-fixed-dim: '#ffb95f'
  on-tertiary-fixed: '#2a1700'
  on-tertiary-fixed-variant: '#653e00'
  background: '#0c141f'
  on-background: '#dce2f4'
  surface-variant: '#2e3542'
typography:
  headline-lg:
    fontFamily: Inter
    fontSize: 28px
    fontWeight: '600'
    lineHeight: 36px
    letterSpacing: -0.02em
  headline-lg-mobile:
    fontFamily: Inter
    fontSize: 22px
    fontWeight: '600'
    lineHeight: 28px
    letterSpacing: -0.02em
  headline-md:
    fontFamily: Inter
    fontSize: 20px
    fontWeight: '600'
    lineHeight: 28px
    letterSpacing: -0.015em
  headline-sm:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '600'
    lineHeight: 24px
    letterSpacing: -0.01em
  body-lg:
    fontFamily: Inter
    fontSize: 15px
    fontWeight: '400'
    lineHeight: 22px
  body-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
  body-sm:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '400'
    lineHeight: 18px
  label-lg:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: '500'
    lineHeight: 18px
  label-md:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
  code-md:
    fontFamily: JetBrains Mono
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 20px
  code-sm:
    fontFamily: JetBrains Mono
    fontSize: 12px
    fontWeight: '400'
    lineHeight: 16px
rounded:
  sm: 0.125rem
  DEFAULT: 0.25rem
  md: 0.375rem
  lg: 0.5rem
  xl: 0.75rem
  full: 9999px
spacing:
  gutter: 1rem
  margin: 1.5rem
  space-xs: 0.25rem
  space-sm: 0.5rem
  space-md: 1rem
  space-lg: 1.5rem
  space-xl: 2rem
---

## Brand & Style
This design system embodies a precision engineering tool aesthetic tailored for software engineers, tech leads, and DevOps teams using SyncPulse AI on Flutter Web. Drawing inspiration from Linear, Raycast, and GitHub Dark Dimmed, the interface prioritizes speed, information density, and zero-friction scanning over decorative flair.

The emotional response is one of calm control and technical authority. By stripping away generic SaaS visual clutter, the UI keeps developers focused on code diffs, branch states, and AI-driven reasoning. The design style is **Minimalist & Technical**, characterized by dark obsidian canvases, crisp 1px hairline borders, high-contrast typography, and purposeful semantic color coding that surfaces critical blockers and alignment states immediately.

## Colors
The color palette is anchored in a `dark` mode foundation designed for extended coding and review sessions without eye strain:
- **Canvas & Surfaces:** Deep Obsidian (`#0B0F17`) serves as the primary application background, while Slate Dark (`#131A26`) defines elevated surface cards, panels, and sidebars.
- **Hairline Borders:** Subtle 1px borders (`#222D40`) separate regions cleanly without relying on heavy drop shadows.
- **Primary (AI Reasoning Indigo/Violet - `#8B5CF6`):** Reserved for AI-generated insights, reasoning indicators, active focus states, and primary interactive actions.
- **Secondary (Aligned Emerald - `#10B981`):** Indicates synced states, passing checks, merged branches, and positive alignment.
- **Tertiary (Warning Amber - `#F59E0B`):** Highlights non-blocking warnings, pending reviews, and stale branches.
- **Error / Critical Blocker (Crimson - `#EF4444`):** Strictly reserved for critical blockers, merge conflicts, failing builds, and destructive actions.

## Typography
The typographic hierarchy pairs **Inter** for all UI chrome, navigation, and prose with **JetBrains Mono** for technical artifacts.
- **UI & Hierarchy:** Inter provides crisp legibility at small sizes on high-DPI displays. Tight negative letter-spacing (`-0.01em` to `-0.02em`) on headlines reinforces a compact, engineered feel.
- **Technical Metadata:** JetBrains Mono (`code-md`, `code-sm`) is mandatory for code diffs, commit hashes, branch names, file paths, and keyboard shortcut hints. Tabular figures should be enabled for timestamps and line numbers to ensure vertical alignment in diff views.

## Layout & Spacing
The design system uses a **12-column fluid grid** optimized for Flutter Web's desktop-first viewport, with a `1rem` (16px) gutter and `1.5rem` (24px) outer canvas margins.
- **Desktop (`>= 1024px`):** Multi-pane layouts (e.g., persistent collapsible sidebar, main diff/workspace area, and an optional right-hand AI reasoning inspector) utilize the full width with `1rem` gutters between panels.
- **Tablet (`600px - 1023px`):** The right-hand inspector collapses into a modal drawer, and the main workspace spans 8 to 12 columns.
- **Mobile (`< 600px`):** Outer margins tighten to `1rem`, and multi-column cards stack vertically into a single-column stream.
- **Spacing Rhythm:** Compact density is key. Use `space-xs` (4px) for tight icon-to-label gaps, `space-sm` (8px) for inline badge groups, `space-md` (16px) for standard card padding, and `space-lg` (24px) to `space-xl` (32px) for major section separation.

## Elevation & Depth
Following a **Low-contrast outlines** and **Tonal layers** approach, this design system avoids heavy drop shadows, which appear muddy on dark backgrounds.
- **Surface Hierarchy:** Depth is communicated through subtle tonal shifts from Deep Obsidian (`#0B0F17`) at the base canvas to Slate Dark (`#131A26`) for cards and panels.
- **Crisp Hairline Borders:** Every elevated surface, card, and interactive container is bounded by a 1px solid border (`#222D40`).
- **Focus & Active States:** Interactive focus uses a 1px ring in AI Reasoning Indigo (`#8B5CF6`) rather than elevation changes. Modals and command palettes (e.g., Raycast-style command bars) may use a subtle, tight ambient shadow (`0 8px 24px rgba(0, 0, 0, 0.5)`) paired with a `#222D40` border to separate them from the underlying workspace.

## Shapes
The shape language is **Soft (`1`)**, balancing technical precision with modern Material 3 ergonomics.
- Standard interactive elements (buttons, inputs, small badges) use `0.25rem` (4px) corner radius.
- Cards, diff containers, and modal dialogs use `rounded-lg` (`0.5rem` / 8px) to `rounded-xl` (`0.75rem` / 12px) to maintain crisp, structured edges without feeling overly pill-like or playful.

## Components
All components adhere to Material 3 behavioral standards adapted for Flutter Web's pointer-driven desktop environment:
- **Buttons:** Primary actions use `#8B5CF6` fill with crisp white text and `0.25rem` radius. Secondary actions are ghost or outlined buttons with a `1px solid #222D40` border and `#131A26` hover fill.
- **Chips & Status Badges:** Compact, `0.25rem` rounded pills using 12% opacity tinted backgrounds of their semantic color (e.g., `#EF4444` for Critical Blockers, `#10B981` for Aligned, `#F59E0B` for Warnings) paired with 1px matching borders and `JetBrains Mono` labels.
- **Lists & Diff Rows:** High-density rows (36px–40px height) separated by `1px solid #222D40` hairlines. Hover states shift the background slightly lighter than `#131A26` without layout shift.
- **Checkboxes & Radio Buttons:** Sharp `0.25rem` checkboxes with `#222D40` borders; checked states fill with `#8B5CF6`.
- **Input Fields & Command Bars:** `#0B0F17` recessed backgrounds with `1px solid #222D40` borders, transitioning to `#8B5CF6` on focus.
- **Cards:** `#131A26` surface, `1px solid #222D40` border, `0.5rem` radius, and `1rem` internal padding.
- **Domain-Specific Components:** Include a **Code Diff Viewer** with line-numbered `JetBrains Mono` gutters, a **Branch Alignment Bar** using semantic status dots, and an **AI Reasoning Callout** featuring a subtle `#8B5CF6` left accent border.