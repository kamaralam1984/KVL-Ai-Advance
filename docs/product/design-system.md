# Design System: "Professional Telecom Control Center"

Source of truth: `apps/web/styles/tokens.css` (Tailwind v4 `@theme`). Live reference: **`/design-system`** in the running app.

## Principles

Real software, real machine, real functionality. Restrained colour, precise spacing, purposeful motion. Status is always tied to real state. Placeholders are labelled.

## Surfaces

| Family        | Tokens                                                                                                                                     | Use                                              |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------ |
| Shell (dark)  | `shell-bg #070d18`, `shell-surface #0d1626`, `shell-elevated #132036`, `shell-border #1f2d45`, `shell-text #e6edf7`, `shell-muted #8fa0b8` | Top bar, sidebar, machine panel, system rail     |
| Panel (light) | `panel-bg`, `panel-surface #fff`, `panel-sunken #f4f7fb`, `panel-border #dce3ed`, `panel-text #0f1b2d`, `panel-muted #586a82`              | Data-dense module panels (mirrors the reference) |

## Accent and status

| Token     | Base (on dark) | `-ink` (text on light) | Meaning                                           |
| --------- | -------------- | ---------------------- | ------------------------------------------------- |
| primary   | `#2a6fe6`      | `#1d5fcf`              | Actions, active navigation (white text 4.65:1)    |
| secondary | `#19b4d8`      | `#0b7c99`              | Active icons, cyan accents                        |
| success   | `#2fbf71`      | `#107443`              | Healthy / connected (ink ≥4.5:1 on tinted badges) |
| warning   | `#f0a83a`      | `#9a5b00`              | Degraded / attention                              |
| danger    | `#e5484d`      | `#c22a30`              | Error / offline / end call                        |
| info      | `#3aa0ff`      | `#1667b8`              | Checking / informational                          |
| idle      | `#5c6b80`      |                        | Idle, not installed                               |
| focus     | `#5aa9ff`      |                        | 2px focus ring                                    |

Contrast: body text on both surfaces meets WCAG AA (muted text ≥ 5.5:1). `-ink` variants exist because base status colours are too light for text on white. Every status also carries a text label (`StatusIndicator` always renders one).

## Type, spacing, radius, shadow, motion, layers

- **Type:** Inter (UI) and JetBrains Mono (identifiers, versions, timestamps), self-hosted via `next/font`. Tabular numerals on by default.
- **Spacing:** Tailwind 4px scale. Panels use `p-4`; grid gaps are `gap-4` (sections) and `gap-3` (KPI tiles).
- **Radius:** `sm 6px` (controls), `md 10px` (cards), `lg 14px` (panels).
- **Shadow:** `shadow-panel` (soft, light surfaces), `shadow-shell` (depth on dark), `shadow-overlay` (dialogs, toasts).
- **Motion:** `duration-fast 120ms`, `base 200ms`, `slow 320ms`, easing `cubic-bezier(.2,0,0,1)`. The LED pulse is used **only** when a real state is active (API online) and only under `motion-safe`. A global `prefers-reduced-motion` rule neutralises animations. No infinite decorative motion.
- **Z-index:** base 0 · sticky 20 · header 30 · drawer 40 · modal 50 · toast 60 · tooltip 70.

## Components (`apps/web/components/ui`)

Button · IconButton · Input · Select · Checkbox · Toggle (switch) · Badge (incl. `planned`, `demo` tones) · Panel / Card · Tooltip · Dialog · Drawer (native `<dialog>`: focus trap, Esc) · Tabs (roving focus) · TableShell (explicit empty row) · Spinner · Skeleton · EmptyState · ErrorState (request ID, retry) · Toast (aria-live) · Breadcrumb · PageHeader · StatusIndicator (LED + label). Navigation item: `components/navigation/nav-item.tsx`.

**Disabled-with-reason pattern:** `disabledReason="Arrives in Phase 7"` disables the control, shows a tooltip and links the reason via `aria-describedby`.

## Shell and machine panel

- Top bar: brand, section links (xl+), notifications and profile (disabled until their phases).
- Sidebar (lg+): the 15 baseline modules. Planned ones show a `P<n>` phase tag and open an honest "not available yet" page. Below lg the sidebar becomes a drawer.
- Machine panel: an inline-SVG desk phone and CSS rack unit. The **API LED and "Platform API" line are live**. Engine LEDs are off and engine rows show their install phase. No raster screenshot is used anywhere.
