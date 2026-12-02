# Design Tokens

Source: `apps/web/styles/tokens.css` (Tailwind 4 `@theme`). Full table and usage: [design-system.md](../product/design-system.md); live gallery at `/design-system`.

Phase 4 changes (accessibility, verified with axe-core):

- `--color-primary` `#2f7cf6` → **`#2a6fe6`** — white button text now 4.65:1 (was 3.94:1, below WCAG AA).
- `--color-primary-hover` → `#1f5fd0`.
- `--color-success-ink` `#13804a` → **`#107443`** — 5.25:1 on tinted success badges (was 4.49:1).
- `Tabs` gained `surface="shell"` for tab lists placed directly on the dark shell.

Status semantics (always paired with a text label, never colour alone): green operational · amber degraded/unknown · red offline · blue informational/checking · grey dashed "not configured / not installed".

Motion: `--duration-fast/base`, `--ease-standard`; all transitions are disabled under `prefers-reduced-motion`; indicators pulse only after a successful real check.
