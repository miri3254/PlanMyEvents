# Implementation status — current state (condensed 2026-11-23)
Current state only. Full dated log and evidence: `implementation_status_history.md` (grep there, don't read whole). Per-task detail: `docs/catering-todo/tasks/NN-*.md`.
Edit rule: REPLACE the relevant line when status changes (date it); don't append narratives. Code presence ≠ verified behavior.
Note: local DB data is dummy data; the user allows overwriting it when needed (still back it up first).

## Implemented (with tests)
- 2026-12-26 System-test findings, last round (34, 38, 39; test_system_findings_final.py): event phone needs ≥7 digits or *NNNN, e-mail needs name@host.tld, only changed values checked (contact_checks.py; negative floor allowed); blank names → 422 (`RequiredName`), double name / unusual stock ask before saving, never block (`GET /app-settings/save-check`, save_checks.py, limit in Settings, default 100,000); validation + framework errors → one Hebrew `detail` string (validation_messages.py); UI uses `apiErrorMessage`. All 40 findings are closed.
- 2026-12-26 System-test findings, round 2 (8, 9, 11, 13, 25, 26, 27, 30, 31, 33; test_system_findings_2026_12_26.py): deleting a product/dish/tool/menu/category in use → 409 naming where (usage_service.py; completed/cancelled events don't block); event needs an existing menu + valid hour; guest warning limit in Settings (guest_limits.py); `?all_meals=true` on waiter/catering PDFs; documents split a shared tool by purpose; RtlParagraph wraps at the real cell width; negative stock valued 0; product kosher field (a real change re-derives its dishes). 
- 2026-12-07 Serving templates (task "חישוב כלים", user-approved design): Settings card `צירופי כלים` (shared/serving-templates) = ServingTemplate + items (inventory tools per disposable/real, serving mode); dish links via DishServingSet.template_id (items read live from the template; editing tools in the dish unlinks to an own copy); Dish.dish_type (core/dish_types.py) + optional DishTypeServingTemplate default, used only when the dish has no serving set. Item quantity_basis `auto` = personal → per set place, central → 1 per 8 (workbook); explicit bases behind "מתקדם". POST /serving-templates/import-workbook adds 18 workbook templates (repeatable; missing tools created with stock 0). All tool pickers searchable. Migration x7a8b9c0d1e2. Tests: test_serving_templates.py, serving-templates spec.
- 2026-12-07 Autofill (user: "קבע לכל מנה סוג לפי התפריטים, אחרת לפי ההבנה שלך"): Settings button "השלמת סוגי מנות וברירות מחדל" → POST /serving-templates/autofill. Imports workbook (19 templates), sets dish_type only where empty: majority of linked menu categories (CATEGORY_TYPE_RULES), else name tokens (NAME_TYPE_RULES, head word first); sets DEFAULT_TEMPLATE_BY_TYPE only for types without a default (סלט: none, varies). Idempotent; reports unknown dishes.
- 2026-12-07 Caterer notes: credit fee = 2.2% × VAT for 1–3 installments (workbook "מקס מעודכן"; >3 clamped); label "סכום העסקה". Sweet pies (פשטיד) = 0 by default, no hot-group share; order quantity typed in the wizard (settings.dish_order_quantities, migration w6); cigars = guests/2 order only. Box calculation removed (form editor, driver sheet table, packing list). Wizard: drinks and desserts separate panels, dish search always shown; menu picker loads all dish pages. Seating arrangement options + מזרח/ארוכים/ח׳ (free text allowed). Serving instructions: WORKBOOK_SERVING_GUIDE (חישוב כלים A12:C59) adds contents line + vessel/utensil fallback per dish; seating total row.
- 2026-12-07 User answers: credit fee ADDED on top of price (discount vs price before fee; revenue/profit exclude fee: `revenue_before_fee`); tray menus cost per tray = MenuCategory.tray_cost, frozen to EventTraySelection.cost_per_tray on approval (migration u4d5e6f7a8b9; editable in category form of tray menus with tray price/quantity); salad_garnish bowls = table_count (ceil); dashboard labor 15% removed.
- 2026-12-07 Calc audit fixes (test_calculation_audit.py): shopping list keeps unconvertible ingredient amounts on their own unit line (was added as product unit, e.g. 3 cloves → 3 kg); merged shopping price = price × merged need; dashboard food cost uses snapshot price + unit-converted ingredient fallback; dashboard periods include the whole last day; events UI no longer shows its own (×units×guests) cost fallback.
- 2026-11-30 Event name = `event_category + family` (stored composed in `name`; form edits family only, `familyFromEventName` strips prefix). Demo events: `FastAPI/scripts/create_demo_events.py` (API, backup first, drafts). Alembic s2 desserts linearized onto r1; local DB migrated.
- 2026-11-30 Kosher rule (user): dairy menu → dairy/parve dishes, meat menu → meat/parve, parve menu → parve only. `services/kosher_rules.py`; enforced in menu_service.add/update_dish_mapping and event_service add_dish_to_event/bulk_save (new dishes only). `/menus/categories/all` returns `allowed_dish_kosher`; dish form disables mismatched categories. test_kosher_rules.py. Dish form: ?/eye tooltips, legacy serving-dishes tab removed from UI (0 rows in DB; backend fallback kept). All tables compact + main width 1760px.

| Area | State | Task |
|---|---|---|
| Drinks | drink_rules.py (workbook C6:G9); 5 pooled products by `drink_type` in category `שתיה`; morning split via is_morning_split; legacy orange_flavored_mode ignored | 20 |
| Rolls | roll_rules.py C3:C6, Fraction, final ceil, no spare; by menu profile; shown in event overview | 22 |
| Tablecloths | tablecloth_rules.py; profile auto-assigned per menu, not user-editable, not event category; ceil + ceil(base/6) spare | 21 |
| Serving tools | 2026-11-23: per-menu mapping default + nullable event dish override, personal/central; wizard also adds catalogue dishes and manual tools outside menu; approved snapshots preserved | 24, 25 |
| Table settings | MenuTemplate.table_setting_items (bases place_setting / serving_group), editable in menu UI | 24, 25 |
| Workbook presets | 23 formulas in workbook_rules.py (sides, sauces, live salads, salads to send), editable in dish UI; g↔kg, ml↔l normalized before stock | 25 |
| Crackers (מציות) | sweet menu: ceil(N/16) packages | 25 |
| Credit fee | 2026-12-07: 2.2% × VAT, 1–3 installments; alternative rate in settings | 25 |
| Workbook tools import | 40 tools, 48 options, 4 menu table settings; new stock 0; repeatable, no overwrite | 25 |
| Menus | `שולחן מתוק` (id 7) and `תפריט שבת` (id 4) exist locally; split-Shabbat as event option was removed by user | — |
Alembic head: z9c0d1e2f3a4 (2026-12-09: y8 tool package, z9 dish-type defaults per serving mode; PR 22 + tools-redesign PR). x7 and earlier applied locally.
- 2026-12-09 tools: disposable tools cost (package price/units → unit price) in production cost + dashboard, deducted on completion/restored; real tools = client per-guest surcharge only. Tools hub with tabs; dish = one kit per serving mode (own tools autosave); type defaults per mode; resolution falls back to the other mode with a warning; event equipment list grouped by source; undo bars.

- 2026-11-30 Dashboard UI redesign (dashboard.ts/html/scss only, same API data): hero + period, KPI cards, revenue/cost/profit chart, upcoming-events timeline restored, profitability table, inventory bar + low-stock list, quick actions. tsc OK + visual check; no spec for dashboard.ts.

## Printed documents (2026-11-24, branch docs/printed-documents; source docs/catering-todo/sources/caterer-document-instructions-2026-11.md)
- All docs on Ginsberger letterhead (assets/blank*.png downscaled). waiter-pdf = serving instructions (hall, phone, floor, seating sides, setting text from workbook, per-dish quantity/serving mode/vessel/cutlery/add-ons, accompanying products). catering-pdf = packing list (replaces unclear "event summary"): food, drinks/rolls, tablecloths, setting, central tools, spare, waiter tools per event/per waiter, extras, boxes. delivery-sheet = driver out (before-leaving + on-arrival checks, 5 stages). NEW return-sheet/pdf = driver return. 2026-11-30: driver instructions = rich text (bold/underline/strike/highlight/lists) from caterer email; default in Settings, per-event copy in event form tab "משלוח ומוביל" (table document_texts, created by startup create_all; alembic t3c4d5e6f7a8 idempotent); form tabs = האירוע והמחיר / בעלי האירוע / משלוח ומוביל (in driver-sheet order); details summary tab redesigned (cards, tablecloth split inputs, grouped documents); Tablecloths: main table_shape gets the computed total; tablecloth_split={rows:[{shape,quantity,mode:add|replace}]} (old {rectangle,square,extra} read as rows, calc `tablecloth_rows`). FIXED: calc settings (tablecloth split etc.) on an APPROVED event now re-freeze snapshot+reservations (Q045, prices kept) — before, screen/docs kept the old snapshot; event form v2: 4 tabs, field hint icons, server price-preview bar, draft-only create, status-change confirm, dirty-close guard, nameless owners allowed. Seating sides moved under guest count; non-tray menus prefill נשים=ceil(g/2), גברים=rest, מזרח empty+מלבן (auto rows follow guests until edited); arrangement = select מלבן/מרובע/עגול.
- New fields: events.seating_sides JSON, event_calculation_settings.tablecloth_split JSON (migration q0f1a2b3c4d5, NOT yet applied locally). Tests: test_event_documents.py.
- Open: extras (gloves, garbage bags, salt…) have no quantities; chulent/soup waiter tools detected by dish name; spare "1 חבילה מזלג+סכין+כף" read as one package each.

## Legacy / partial (don't assume correct)
- Waiter/catering PDFs: use aggregated tool contributions; old events without contribution metadata fall back to legacy `dish.serving_dishes`.
- Tables (user decision 2026-11-23): single `EventCalculationService.table_count` = ceil(guests/8), sweet ceil(guests/16); used by event response, waiter/catering PDFs, calc 'table' basis. 60% rule and shape capacities removed.
- Menu profile (regular/sweet/shabbat) always from MenuTemplate.tablecloth_profile (LEGACY_PROFILES fallback), incl. drinks; no name text matching.
- Unconfirmed code rules (not from client): waiters ceil(guests/50)×2 (single `waiter_count`); sweet hot-dish name detection/regrouping (`_calculate_sweet_hot_groups`).
- Units/cost (user answers 2026-11-23, see docs/catering-todo/business-questions-2026-11-23.md): recipe = one yield unit serving Dish.serving_size (unit type still guests only — variable unit not yet modelled); EventDish.quantity = units = ceil(guests/serving_size), ALWAYS rescaled on guest change, upgrade/extra dishes sized the same; shopping/deduct/restore currently = ingredient × units in raw materials — OUTDATED: user 2026-11-24 wants PREPARED DISH UNITS via linked prepared Product (task 09, pending); Dish.base_price = cost PER PERSON → production cost = base_price × guests incl. gifts. Dashboard revenue = final_price else calculated.
- Pricing conversions (2026-11-25): editable defaults include cup↔gram and tablespoon/teaspoon/pinch↔gram or ml. A dish price is saved only after every ingredient, conversion and guest-serving yield is known; recipes with another yield unit remain unpriced rather than being treated as a per-person cost.
- Shopping list: client complained of two shopping lists — purpose unresolved (task 18).
- `_calculate_production_cost` skips is_gift dishes (gifts still cost money) — task 16.
- Food requirements don't net out other events' commitments; ToolReservation is per-day reservation, not real return tracking.

## Known bugs (reproduced in service tests, NOT fixed)
- FIXED 2026-12-07: restore_stock/deduct share `_stock_movements`; Event.stock_deducted_at (migration v5e6f7a8b9c0, backfilled for completed) blocks double deduct/restore and restore of never-deducted events.
- FIXED 2026-12-07: a dish's active calc rule (its product_id or replaces_ingredient_product_id) hides only THAT dish's recipe line for that product (`rule_covered_ingredients`; was event-wide replaced ids). Approved snapshot summary refreshes live stock/shortage (quantities frozen); completed keeps frozen figures.
- Min guests: MenuTemplate.min_guests wins (constants only without template); below minimum = WARNING (EventResponse.warnings), never a block. Category quota over = warning only (UI already).

## Lifecycle rules (2026-11-23, test_event_lifecycle_rules.py)
- Approve → all EventDish.is_draft=False (UI never calls /dishes/finalize). מאושר→טיוטה → delete calc snapshot, clear dish snapshot prices, release reservations, dishes back to draft.
- Approved events are editable WITH A WARNING (UI confirm + EventResponse.warnings); after the change the calc snapshot + reservations are rebuilt, existing dish snapshot prices stay, new dishes get current price. Completed events: 400. Menu change deletes previous menu's dishes (UI confirms first). Stock may go negative on completion (logged). Sweet sigars = ceil(guests/2) (workbook D13).
- Menu change (draft) re-resolves base_price_per_guest + real_dishes_extra from MenuTemplate and reprices.
Proposal (not approved): `docs/catering-todo/inventory-simplification-review.md`.

## Not started (open tasks)
01–04 menus · 05–08 recipe DB imports (2026-11-24: local staging in `מתכונים/recipe-json-2026-11-24/`, 217 products, 160 recipes/variants/subrecipes; 34 artifact checks passed; no DB import) · 09 prepared inventory (do first) · 10 waiter page · 11 packing · 12 installment fees (partly by 25) · 13–14 delivery out/return · 15 desserts · 16 bonuses · 17 branding · 18 document purpose. Sweet dish package: postponed by user.

## Open business decisions (ask; never invent)
- O01 Tablecloths: base/rounding/spare DECIDED (task 21); shape split (rect/square) still open.
- O02 Stock unit for salad/rice/sauce/kugel and relation to a person portion; live-salad default units decided 2026-11-23: vegetables kg, leafy greens/mushrooms packages; configurable. Carrots/potatoes packages when configured.
- O03 Desserts: types, amounts and client price are editable in Settings (2026-12-26). Open: whether dessert cost joins production cost.
- O04 2026-11-23: serving mode per menu/event, dedicated linked vessels; double transparent bowl = one named tool; optional sweet potato/salad is manual gift. Two kugel types remain unresolved. Salt shakers/booklets excluded from automatic calculation.
- O05 "One spare" = unit or package; meaning of "per dish"; general item quantities.
- O06 Fees: workbook 2.74%/3.87%×1.18 vs email 2.75%/3.90% incl.; base and whether it replaces the clearing fee.
- O07 Purpose of event summary; which two shopping lists the client saw.
- O08 Which bonuses are automatic, quantities, client display.
- O09 Valid recipe version on conflicts, missing yields, alternatives, "above 60/70" thresholds, menu selection limits.
- O10 Parties' identity, seat/table counts per side.
- O11 Night return location, no-answer handling, digital tracking need.
- O12 DECIDED 2026-11-30: parve menu = parve dishes only. Data gap: most templates carry default "פרווה" though they hold meat (ליל שבת ×2 mappings, MEAT_EVENTS) — user must set real kosher per menu; existing mappings/draft event dishes are not removed, only new ones blocked.
- O13 (2026-11-30) REMINDER: user wants to rework dish tab "הכלים הנדרשים להגשת המנה" (serving sets + workbook calc rules) — simplify UX; not started.
- O12 DECIDED 2026-12-07: 15% labor cost removed from dashboard (was invented).
- Q151 (2026-11-30) dishware "משולב": pricing/tools undecided (calculated as disposable); asked caterer.
- O13 Upgrade dish added in wizard with quantity 1 unit (not ceil(guests/serving_size)) — confirm.
- Other source conflicts: cigars 125 not in dish summary; snacks 0.05 vs "1 package".
