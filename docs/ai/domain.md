# Domain model & business flow (verified against code 2026-11-23)
Client requirements (targets): `Angular/.ai/catering_requirements.md` (R-numbers). Open decisions O01–O11: `Angular/.ai/implementation_status.md` (grep "O0"). This file = how the system works NOW.

## Glossary (Hebrew UI ↔ code)
| Hebrew | Code | Notes |
|---|---|---|
| מוצר / חומר גלם | Product | stock `quantity_in_stock` in `unit` (UnitType: g/kg/ml/l/tsp/unit…); `package_quantity`; category ProductCategory (`שתיה` = drinks, `נוזלים` = non-drink liquids) |
| מנה | Dish | `base_price` (internal cost), `client_price` (default surcharge when marked as an upgrade in a menu, and for a dish added outside the menu), `serving_size` |
| מתכון / רכיב | DishIngredient | product + quantity + unit per serving (`is_serving_component` is unused, removed from the screens 2026-12-30) |
| כלי / ציוד | Tool | category/sub_category; reusable stock reserved per day |
| סט הגשה (אמיתי / חד"פ) | DishServingSet (+Item) | `serving_mode` personal/central; alternatives chosen by event `is_real_dishes`; Item `quantity_basis` dish_unit/event/table/guest/place_setting/serving_group |
| בחירת סט לאירוע | EventDishServingSelection | saved by wizard |
| כלל חישוב למנה | DishCalculationRule | presets from workbook_rules.py (23 formulas) |
| תפריט | MenuTemplate | name = menu type (free text, e.g. בשרי, שבת, שולחן מתוק); `min_guests`; `tablecloth_profile` = key of a calculation row in Settings (`menu_rows`), a required category since 2026-12-30: שבת / שולחן מתוק / אירוע רגיל / תפריט מגשים, editable in Settings → קטגוריות התפריטים; `disposable/real/tray_setting_id` (כלים לסועד; null = default) |
| קטגוריה בתפריט | MenuCategory | `quota` = how many dishes can be chosen (NULL = unlimited); tray fields |
| שיוך מנה לתפריט | DishMenuMapping | one dish ↔ many menus; default_serving_mode personal/central, event dish override wins |
| אירוע | Event | menu, guest_count, details, delivery/hall fields, status; `category` = סוג השמחה (the occasion, not the menu category) |
| מנה באירוע | EventDish | `quantity` = dish units (ceil(guests/serving_size)); recipe & base_price are per unit, nullable `serving_mode` override, `is_gift` (bonus — not charged but still costs), snapshot prices |
| מגשים / קרטונים / תעודות משלוח | EventTraySelection / EventBox / EventDeliveryNote | |
| הגדרות חישוב | EventCalculationSettings | installments, rate, VAT, drink choices… |
| שורת כלים ידנית | EventManualToolRow | |
| שריון כלים | ToolReservation | per event/day; released on cancel/complete |
| צילום מצב | EventCalculationSnapshot + EventDish snapshot_*_price | frozen at approval — never mutate |

## Event lifecycle (event_service.change_status; transitions in core/constants.py)
טיוטה → מאושר | בוטל · מאושר → הסתיים | בוטל | טיוטה · בוטל → טיוטה · הסתיים → (none)
- → מאושר: `_snapshot_prices` + `calculations.snapshot_event` (freezes summary, creates ToolReservations).
- מאושר → הסתיים: `_deduct_inventory` (recipe ingredients × EventDish.quantity (units; replaced ingredients skipped), unit-converted, PLUS calc product_requirements; floor at 0) + release reservations.
- Auto-complete: `complete_past_approved_events` runs inside get_events/get_event/get_events_in_range for approved events dated before today.
- → בוטל: releases reservations only (no food returned). `restore_stock` exists only as POST /events/{id}/restore-stock; known bugs (double restore, over-restore) — see implementation_status "תוספת בדיקת מלאי".

## User flow (UI)
1. Events screen (`/events`): create event, pick menu, fill details (guests, date, hall, delivery).
2. Wizard (`/events/:id/select-dishes`): choose dishes per category within quota; serving set selection.
3. Event overview shows auto calculations: drinks, rolls, tablecloths, table settings, tools, credit fee.
4. Documents: waiter PDF, catering PDF, shopping list (JSON + PDF), delivery sheet PDF, equipment list, Excel.
5. Approve → snapshot; on event day/after → completed → stock deducted.

## Calculation engine (EventCalculationService.summarize)
Base N = guest count (or ordered portions per rule). The numbers come from the calculation row the menu is linked to = the category (`menu_row(event)`, config `menu_rows`); its `kind` (`_menu_calculation_profile`: regular/sweet/shabbat/tray) picks the behaviour. Never by menu name or event category. Approved events keep their row (snapshot config `menu_link`).
- EVERY number below is a default only (2026-12-27): it is edited in Settings → חישובים (`calculation_config.py`) and most quantities can be typed per event (`event_calculation_settings.quantity_overrides`). Drafts follow Settings live; approval freezes the config in a snapshot; events approved before it use `LEGACY`. Never add a hard number to a rule module.
- Trays (user 2026-12-30): a dish of the fixed type "מגש אירוח" (`core/dish_types.TRAY`), and every dish of a tray menu, is counted ONLY by the trays typed in the event, never by guests; none typed = 0 and a warning. `Dish.tray_guests` / `tray_portions` are information only. A tray dish is ordered and stocked in whole trays; another dish of a tray menu in trays × units per tray when known.
- Dish order quantity: typed in event → trays → units per guest of the dish in the menu → of the category (shared equally) → by recipe. Sweet table amounts live ONLY in the menu (user 2026-12-30; `DishMenuMapping.shares_with_id` = shares the amount of another dish; a missing amount is a warning); Settings has no list.
- Setting surcharge: menu_templates.setting_surcharge (null = tray menus only), prices in config `setting_prices`; sweet full setting = event_calculation_settings.full_setting, per table.
- No split Shabbat menu (user 2026-12-30): two menus for one occasion are two separate events. Old approved snapshots may still hold split rows.
- Nothing is matched by words (user 2026-12-30): fixed items go out with chosen `dish_ids` when `with_dishes`; `menus` = category keys; rolls and matzot use the product chosen in Settings, drinks also the product card's drink_type.
- Explanations of quantities (`formula_label`) are plain sentences, never calculations (user 2026-12-30): helpers in services/plain_words.py; `with_old_labels` rewords the snapshots of events approved earlier when they are read.
- Fixed items (gloves, garbage bags, salt, spare, waiter tools) = config `fixed_items`; extra products per event = `extra_products`.
- Drinks: drink_rules.py (workbook C6:G9). 5 types (פפסי, פפסי מקס, מיץ, מים, סודה); one pooled Product per `drink_type`.
- Rolls: roll_rules.py (C3:C6), per guest × `rolls.multipliers` of the category (Shabbat 2, every Shabbat menu, night or morning; user 2026-12-30). Kinds may total over 100%, each percent of the multiplied total.
- Tablecloths: tablecloth_rules.py, one for each table (2026-12-30: guests ÷ `tables.guests_per_table`, or the tables typed in the event) × the multiplier of the category, rounded, + ceil(base/6) spare. Sweet table: `sweet_share` of the guests, all of them with a full setting.
- Default set per calculation row (2026-12-28): `TableSettingKind.default_profiles` = keys of `menu_rows`; order = event, menu, row, kind sweet/shabbat, group default (`profile_keys`).
- Per-guest sets (2026-12-27): table_setting_kinds, groups disposable / real / tray, one default each, more kinds chosen per menu (*_setting_id). Regular menu: set places (sweet = half) by the event's dishware; tray menu: only the spare set × guests (source tray_spare). Rules in table_setting_rules.py. Dishware is only חד פעמי / כלים אמיתיים.
- Tray event tablecloths (2026-12-28): not from guests; settings.tray_tablecloths typed per event → menu_templates.tray_tablecloths → default in Settings (2, services/tray_tablecloths.py). One kind only: tablecloth_split rows are ignored.
- Portions per guest (2026-12-28): config `portions` {sweet 3, tray 3 (user 2026-12-28, not in the workbook), 0 = off} → event_calculation_settings.portions_per_guest. Sweet scales the amounts of the menu by value/3; trays: guests × value shared by the chosen dishes, `suggested_trays` offered in the wizard, never set by itself (trays change the price).
- Food cost (2026-12-28): dish cost per guest × the order quantity when one was decided (menu, typed), else × guests; approved events use the approved quantities. Trays cost per tray.
- Per-guest set (2026-12-28), first that exists: chosen/edited in the event → chosen in the menu → default of the kind of menu (sweet / Shabbat) → default of the group (disposable / real / tray).
- Serving tools: DishServingSet resolution; central tools per place_settings/8.
- Workbook presets (sides, sauces, live salads, salads to send): workbook_rules.py; mass/volume normalized before stock.
- Desserts (2026-12-26): list, units per guest and client pricing are edited in Settings; dessert_rules.py. ceil(N × per_guest) split equally between the event's chosen desserts; own units_per_guest is on top; typed quantity wins. Pricing included/per_guest/per_unit/per_event is a line in `_price_parts`. Approval freezes a copy (event_dessert_choices.config); their stock price × units is part of production cost in every pricing mode (`desserts_cost`, 2026-12-27; frozen in the approval snapshot trace). Sets (2026-12-27): per dessert percent = ceil(guests × percent/100); without percent = equal part of what is left of the total. Percent in a set (2026-12-28) = share of ceil(N × per_guest), not of the guests; configs frozen earlier have no `percent_of` and keep the share of the guests.
- Crackers (מציות) in sweet: ceil(N/16) packages.
- Credit fee: installments 1–6 per workbook rates × VAT (settings-editable). Base: typed amount → agreed final_price → calculated price (2026-12-28).
- Tables: `table_count` = ceil(N/8), sweet ceil(N/16) (one function for UI, PDFs, calc). Waiters: `waiter_count` (config, default 2/3 per 50, Shabbat 3/4 per 70).
- Sweet-table dishes: units per guest in the menu (sheet "חישוב מנות שולחן מתוק", 2026-11-08 file); pies = 0, typed in the event.
- Legacy still present: legacy `serving_dishes` in waiter/catering PDF fallback.
All formulas: Python `Fraction`, round only at the end, as the source workbook does.

## Sources of truth for business values
1. User's explicit decision in chat (record it in the task file). 2. Original workbook `© חישובים קיטרינג גינסברגר © (3).xlsx` (review: docs/catering-todo/excel-review-2026-11-17/report.md). 3. Word menus/recipes (docs/catering-todo/sources.md). Code defaults and old docs are NOT sources. Conflicts → ask, don't pick.

## Roundings and units (2026-12-28)
- `config["rounding"]["dishes"]` also decides the whole units of a dish in a regular menu (`EventService._whole_units`, at least 1); saving it recounts drafts, except quantities typed by hand.
- One conversion source: `UnitConversionService` (Settings). Calculated rows are converted by `EventCalculationService.convert`; both directions of a pair are kept equal by the service. No conversion = warning, and no stock is taken.
- "One per table" tools follow the number of tables typed in the event (`set_tables`).
