# Design system — implementation reference
Updated 2026-11-28 (app-wide visual unification).

## Single source of truth
- `Angular/src/styles.scss` owns tokens and shared components. Never define a raw
  color, radius, shadow or page header in a component stylesheet; use the tokens.
- Sections: 1 tokens (light) + PrimeNG/Material aliases, 2 dark mode, 3 base/typography,
  4 page header, 5 toolbar/filters/search, 6 cards/panels/tables, 7 buttons,
  8 form controls (PrimeNG + native), 9 dialogs (PrimeNG + Material), 10 badges/tags,
  11 shell/utilities/responsive.

## Tokens
- Brand: `--primary` hsl(24,95%,53%), `--primary-dark`, `--primary-darker`, `--primary-light`,
  `--gradient-primary`, `--gradient-primary-hover`. One accent only — the old indigo/violet
  (#6366f1, #8b5cf6) and backup-page purple (#667eea) are gone.
- Surfaces: `--background`, `--card-bg`, `--surface-raised/subtle/sunken/hover`. No literal
  white/grey; every surface follows dark mode.
- Status: `--success|warning|danger|info` with `-dark` and `-soft` variants (data/state colors,
  not accents). Kosher: `--kosher-dairy|meat|parve`.
- Radii: `--radius-xs 8 / sm 10 / md 12 / lg 16 / xl 20 / pill`. Shadows: `--shadow-xs|sm|md|lg`,
  `--shadow-glow|hover`, `--focus-ring`. Controls: `--control-h 44px`, `--control-h-sm 36px`.
- PrimeNG/Material aliases (`--surface-*`, `--text-color*`, `--input-bg`, `--mdc-dialog-*`)
  are defined in both themes, so component fallbacks never leak a hard-coded color.

## Page header (every screen)
```html
<div class="page-header">
  <div class="page-icon"><i class="pi pi-..."></i></div>
  <div class="page-title"><h1>כותרת</h1><p>תיאור</p></div>
  <div class="header-actions"><!-- buttons --></div>
</div>
```
`.header-card` (dishes/products/tools), `.settings-header`, `.dashboard-header`,
`.event-header-card` and `.wizard-header` are aliases of the same component: 52px gradient
icon tile, 1.6rem gradient title, muted subtitle, actions pushed to the far side.

## Other shared rules
- Filled buttons are always the brand gradient at `--radius-md`, including PrimeNG
  `success`/`info`/`help` severities. Outlined and text buttons keep their severity color
  (Excel export stays green).
- Page containers (`.dishes-container`, `.events-page`, …) carry no padding/width of their own;
  the shell (`app.scss`) provides 24px padding and the 1400px column.
- Dialogs: PrimeNG and the Material receipt-scan dialog share the gradient header, white title,
  subtle content surface and `--radius-lg`.
- Native `<button> <input> <select> <textarea>` inside `.app-main` (event wizard, inline editors)
  inherit the shared control look.
- Heebo, Hebrew RTL; use logical properties (`margin-inline-start`) for alignment.
- Client wants branded print/export. PDF layout is `FastAPI/app/utils/pdf_generator.py`
  (assets: `FastAPI/app/assets/blank.png`, `blank_pages.png`, `fonts/Heebo-*.ttf`); Excel has a
  separate export service. Screen CSS does not brand PDFs.
- Confirm audience before sharing a layout: internal costs/stock notes must not reach client output.

## Known leftovers
- `Angular/src/app/components/dishes/dishes.scss` is not referenced by any component
  (`dishes.component.ts` uses `dishes.component.scss`); treat it as dead code.
