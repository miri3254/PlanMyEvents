import { ChangeDetectorRef, Component, EventEmitter, Input, OnDestroy, OnInit, Output } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Observable, Subject, map, takeUntil } from 'rxjs';
import { ButtonModule } from 'primeng/button';
import { MultiSelectModule } from 'primeng/multiselect';
import { SelectModule } from 'primeng/select';
import { MessageService } from 'primeng/api';
import {
  CalculationConfig, CalculationConfigResponse, CalculationProfile, CalculationUsage, FixedItemGroup, FixedItemRule, GarnishRule, MenuCalculationRow,
  MenuLink, ProductCreate, RowAmounts, RoundingKey, RoundingMode, SweetDishRule,
} from '../../core/models/api.models';
import { apiErrorMessage } from '../../core/utils/api-error.util';
import { ApiCalculationSettingsService } from '../../services/api-calculation-settings.service';
import { ApiDishService } from '../../services/api-dish.service';
import { ApiProductService } from '../../services/api-product.service';
import { ApiToolService } from '../../services/api-tool.service';

interface StockItem { id: number; name: string; unit: string; }
export type CalculationTab = 'waiters' | 'portions' | 'drinks' | 'sweet' | 'garnish' | 'fixed' | 'rounding' | 'prices' | 'events' | 'stock' | 'display';
/** The parts of the numbers in each tab: what "original numbers" restores, and what counts as a change in it. */
const TAB_SECTIONS: Record<CalculationTab, (keyof CalculationConfig)[]> = {
  waiters: ['tables', 'waiters'],
  portions: ['portions'],
  drinks: ['menu_rows', 'default_row', 'drinks', 'rolls', 'tablecloths', 'crackers', 'serving_texts'],
  sweet: ['sweet_dishes'],
  garnish: ['garnishes', 'meat'],
  fixed: ['fixed_items'],
  rounding: ['rounding'],
  prices: ['setting_prices', 'fees'],
  events: ['events'],
  stock: ['shopping'],
  display: ['general'],
};
export const CALCULATION_TABS = Object.keys(TAB_SECTIONS) as CalculationTab[];

/**
 * Every number and rule of the event calculations (user 2026-12-27). The Settings page chooses which part is
 * shown (`tab`); all the parts are one draft with one save. The server calculates; a save reaches every
 * draft event, approved events keep the numbers of their approval.
 */
@Component({
  selector: 'app-calculation-settings',
  standalone: true,
  imports: [CommonModule, FormsModule, ButtonModule, MultiSelectModule, SelectModule],
  templateUrl: './calculation-settings.component.html',
  styleUrls: ['./calculation-settings.component.scss'],
})
export class CalculationSettingsComponent implements OnInit, OnDestroy {
  config: CalculationConfig | null = null;
  private defaults: CalculationConfig | null = null;
  private saved = '';
  @Input() tab: CalculationTab = 'waiters';
  /** The tabs that hold changes that were not saved yet. */
  @Output() readonly unsaved = new EventEmitter<CalculationTab[]>();
  dirty = false;
  saving = false;
  loadFailed = false;
  products: StockItem[] = [];
  tools: StockItem[] = [];
  dishes: { id: number; name: string }[] = [];
  /** Everything a fixed item can be: 'p12' is product 12, 't5' is tool 5. */
  linkOptions: { label: string; items: { label: string; value: string }[] }[] = [];
  creating = false;
  /** The menus of the system, and the calculation row of each ('' = not linked, the default row counts). */
  menus: MenuLink[] = [];
  private savedLinks: Record<number, string> = {};
  usage: CalculationUsage | null = null;
  usageFailed = false;
  /** Dishes that are in no row of the sweet table yet, so a dish can never be in two rows. */
  freeDishes: { id: number; name: string }[] = [];
  /** Of those, the dishes that are offered in a sweet table menu. */
  sweetWithoutRow: { id: number; name: string }[] = [];
  private dishNames = new Map<number, string>();
  /** Fixed items whose extra details are shown. */
  readonly open = new Set<FixedItemRule>();

  readonly profiles: { key: CalculationProfile; label: string }[] = [
    { key: 'regular', label: 'אירוע רגיל' }, { key: 'sweet', label: 'שולחן מתוק' },
    { key: 'shabbat', label: 'שבת' }, { key: 'shabbat_split', label: 'שבת מפוצלת' },
  ];
  readonly rowFields: { label: string; hint: string; values: (config: CalculationConfig) => RowAmounts }[] = [
    { label: 'לחמניות', hint: 'לחמניות לכל סועד. למשל 1.5', values: c => c.rolls.per_portion },
    { label: 'מפות', hint: 'סועדים למפה אחת. 0 = בלי מפות', values: c => c.tablecloths.portions_per_cloth },
    { label: 'להכפיל את המפות', hint: 'פי כמה. 1 = בלי הכפלה, 2 = שתי סעודות', values: c => c.tablecloths.multipliers },
    { label: 'מציות', hint: 'סועדים לחבילה אחת. 0 = בלי מציות', values: c => c.crackers.portions_per_pack },
  ];
  readonly breads: { label: string; rule: (config: CalculationConfig) => { product_id: number | null } }[] = [
    { label: 'לחמניות', rule: c => c.rolls }, { label: 'מציות', rule: c => c.crackers },
  ];
  readonly roundingRows: { key: RoundingKey; label: string; hint: string }[] = [
    { key: 'dishes', label: 'כמויות של מנות', hint: 'בכל סוגי התפריטים. למשל 100 סועדים ומנה שמספיקה ל־30 הם 3.33: למעלה 4, למטה 3. מנה שנבחרה תמיד נספרת לפחות פעם אחת' },
    { key: 'garnishes', label: 'תוספות, רטבים וסלטים', hint: 'בלי עיגול: חלק מקערה או מחבילה נשאר חלק, כמו בקובץ של הלקוח. מנה שמסומן בה "עיגול למעלה" תמיד מתעגלת למעלה' },
    { key: 'meat', label: 'בשר שנספר ביחידות', hint: 'למשל חצאי חזות. בשר שנמדד בק"ג לא מתעגל' },
    { key: 'rolls', label: 'לחמניות', hint: 'הסך הכול לאירוע, למשל 61 סועדים × 1.5 = 91.5' },
    { key: 'tablecloths', label: 'מפות', hint: 'המספר שלפני הספייר. מפות הספייר תמיד מתעגלות למעלה' },
    { key: 'crackers', label: 'מציות', hint: 'חבילות שלמות לאירוע' },
    { key: 'waiters', label: 'מלצרים', hint: 'כמה קבוצות של סועדים יש. למשל 61 סועדים בקבוצות של 50: למעלה 2 קבוצות, למטה קבוצה אחת. תמיד לפחות קבוצה אחת' },
  ];
  readonly roundingModes: { key: RoundingMode; label: string }[] = [
    { key: 'up', label: 'למעלה' }, { key: 'nearest', label: 'למספר הקרוב' }, { key: 'down', label: 'למטה' }, { key: 'none', label: 'בלי עיגול' },
  ];
  readonly fixedGroups: { key: FixedItemGroup; label: string; hint: string }[] = [
    { key: 'extras', label: 'תוספות וציוד נלווה', hint: 'יוצאים לכל אירוע לפי המספרים כאן, ומופיעים באירוע, ברשימת הקניות ובדפים. הכמות יורדת מהמלאי של המוצר שנבחר.' },
    { key: 'spare', label: 'ספייר', hint: 'ציוד פשוט שיוצא לביטחון. כלי חד פעמי יורד מהמלאי והעלות שלו נכנסת לעלות האירוע. בתפריט מגשים הספייר נקבע בנושא "עריכת שולחן לסועד".' },
    { key: 'waiter_event', label: 'כלי מלצר לאירוע', hint: 'יוצאים פעם אחת לאירוע וחוזרים אחריו. כלי אמיתי נשמר לתאריך של האירוע ולא יורד מהמלאי.' },
    { key: 'waiter_each', label: 'כלי מלצר לכל מלצר', hint: 'נספרים לפי מספר המלצרים באירוע.' },
  ];
  readonly bases: { key: FixedItemRule['basis']; label: string }[] = [
    { key: 'event', label: 'אירוע' }, { key: 'table', label: 'שולחנות' }, { key: 'waiter', label: 'מלצרים' },
    { key: 'guest', label: 'סועדים' }, { key: 'beyond_setting', label: 'סועדים מעבר לערוכים' },
  ];
  readonly menuKinds = [
    { key: 'regular', label: 'רגיל' }, { key: 'sweet', label: 'שולחן מתוק' }, { key: 'shabbat', label: 'שבת' }, { key: 'tray', label: 'מגשים' },
  ];
  private readonly allUnits = ['יחידות', 'חבילה', 'אריזה', 'קופסה', 'שקית', 'בקבוק', 'שרוול', 'גרם', 'ק"ג', 'מ"ל', 'ליטר'];
  readonly units = ['יחידות', 'חבילה', 'גליל', 'גרם', 'ק"ג', 'מ"ל', 'ליטר'];
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly api: ApiCalculationSettingsService,
    private readonly productService: ApiProductService,
    private readonly toolService: ApiToolService,
    private readonly dishService: ApiDishService,
    private readonly messages: MessageService,
    private readonly cdr: ChangeDetectorRef,
  ) {}

  ngOnInit(): void {
    this.load();
    const byName = <T extends { name: string }>(rows: T[]) => rows.sort((a, b) => a.name.localeCompare(b.name, 'he'));
    // limit 200 = all of them: the services follow the pages.
    const lists: [string, Observable<unknown>][] = [
      ['המוצרים', this.productService.getProducts({ limit: 200 } as any).pipe(map(page =>
        this.products = byName(page.items.map(({ id, name, unit }) => ({ id, name, unit: unit || 'יחידות' })))))],
      ['הכלים', this.toolService.getAllTools().pipe(map(rows => this.tools = byName(rows.map(({ id, name }) => ({ id, name, unit: 'יחידות' })))))],
      ['המנות', this.dishService.getDishes({ limit: 200 } as any).pipe(map(page => this.dishes = byName(page.items.map(({ id, name }) => ({ id, name })))))],
    ];
    for (const [label, list] of lists) list.pipe(takeUntil(this.destroy$)).subscribe({
      next: () => { this.refreshLinkOptions(); this.cdr.markForCheck(); },
      error: () => this.messages.add({ severity: 'warn', summary: `רשימת ${label} לא נטענה` }),
    });
  }

  private loadUsage(): void {
    this.api.usage().pipe(takeUntil(this.destroy$)).subscribe({
      next: usage => {
        this.usage = usage;
        this.usageFailed = false;
        this.dishNames = new Map(usage.dishes.map(dish => [dish.id, dish.name]));
        this.sortDishes();
        this.cdr.markForCheck();
      },
      error: () => { this.usageFailed = true; this.cdr.markForCheck(); },
    });
  }

  private sortDishes(): void {
    if (!this.config || !this.usage) return;
    const taken = new Set(this.config.sweet_dishes.flatMap(row => row.dish_ids));
    const inMenu = new Set(this.usage.sweet_menu_dishes);
    this.freeDishes = this.usage.dishes.filter(dish => !taken.has(dish.id));
    this.sweetWithoutRow = this.freeDishes.filter(dish => inMenu.has(dish.id));
  }

  private refreshLinkOptions(): void {
    const options = (prefix: string, rows: StockItem[]) => rows.map(row => ({ label: row.name, value: prefix + row.id }));
    this.linkOptions = [{ label: 'מוצרים', items: options('p', this.products) }, { label: 'כלים', items: options('t', this.tools) }]
      .filter(group => group.items.length);
  }

  load(): void {
    this.loadUsage();
    this.loadFailed = false;
    this.api.load().pipe(takeUntil(this.destroy$)).subscribe({
      next: response => this.apply(response),
      error: () => { this.loadFailed = !this.config; this.cdr.markForCheck(); },
    });
  }

  private apply(response: CalculationConfigResponse): void {
    this.config = response.config;
    this.defaults = response.defaults;
    this.saved = JSON.stringify(response.config);
    this.menus = response.menus.map(menu => ({ ...menu }));
    this.savedLinks = Object.fromEntries(response.menus.map(menu => [menu.id, menu.row]));
    this.open.clear();
    this.changed();
    this.cdr.markForCheck();
  }

  /** Compares with what was saved, so putting a number back leaves nothing to save. */
  changed(): void {
    const saved = JSON.parse(this.saved) as CalculationConfig;
    const tabs = CALCULATION_TABS.filter(tab => TAB_SECTIONS[tab].some(section =>
      JSON.stringify(saved[section]) !== JSON.stringify(this.config![section])));
    if (Object.keys(this.changedLinks()).length) {
      for (const tab of ['waiters', 'drinks'] as CalculationTab[]) if (!tabs.includes(tab)) tabs.push(tab);
    }
    this.dirty = tabs.length > 0;
    this.sortDishes();
    this.unsaved.emit(tabs);
  }

  modesOf(key: RoundingKey) {
    return key === 'garnishes' ? this.roundingModes : this.roundingModes.filter(mode => mode.key !== 'none');
  }

  addMeat(): void {
    this.config!.meat.push({ key: '', name: '', portions_per_unit: 0, unit: 'ק"ג' });
    this.changed();
  }

  percent(value: number | null): number | null {
    return value == null ? null : Math.round(value * 100000) / 1000;
  }

  share(value: number | null): number | null {
    return value == null ? null : value / 100;
  }

  get garnishGroups(): string[] {
    return [...new Set(this.config!.garnishes.map(item => item.group))];
  }

  remove<T>(rows: T[], index: number): void {
    rows.splice(index, 1);
    this.changed();
  }

  addDrink(): void {
    this.config!.drinks.items.push({ key: '', name: '', round: 'up', product_id: null,
      portions_per_bottle: Object.fromEntries(this.config!.menu_rows.map(row => [row.key, 0])) });
    this.changed();
  }

  // ── calculation rows and their menus ──
  menusOf(row: MenuCalculationRow): MenuLink[] {
    return this.menus.filter(menu => menu.row === row.key);
  }

  menusOutside(row: MenuCalculationRow): MenuLink[] {
    return this.menus.filter(menu => menu.row !== row.key);
  }

  placeOf(menu: MenuLink): string {
    const row = this.config!.menu_rows.find(item => item.key === menu.row);
    return row ? ` (עכשיו ב"${row.name}")` : '';
  }

  emptyNote(row: MenuCalculationRow): string {
    const from = this.config!.menu_rows.find(item => item.split_to === row.key);
    return from ? `אין. השורה משמשת כשסעודת הבוקר מפוצלת באירוע של "${from.name}"` : 'אין, ולכן השורה עוד לא משפיעה על אף אירוע';
  }

  get unlinkedMenus(): string {
    return this.menus.filter(menu => !menu.row).map(menu => menu.name).join(', ');
  }

  get defaultRowName(): string {
    return this.config!.menu_rows.find(row => row.key === this.config!.default_row)?.name || '';
  }

  link(menu: MenuLink, row: string): void {
    menu.row = row;
    this.changed();
  }

  pick(picker: HTMLSelectElement, row: MenuCalculationRow): void {
    const menu = this.menus.find(item => String(item.id) === picker.value);
    picker.value = '';
    if (menu) this.link(menu, row.key);
  }

  /** The tables that hold one entry for every calculation row. */
  private rowTables(config: CalculationConfig): Record<string, any>[] {
    return [config.waiters, config.drinks.multipliers, config.tablecloths.portions_per_cloth, config.tablecloths.multipliers,
      config.rolls.per_portion, config.crackers.portions_per_pack, ...config.drinks.items.map(item => item.portions_per_bottle)];
  }

  /** A new row starts with the numbers of the default row; nothing changes until a menu is linked to it. */
  addMenuRow(): void {
    const c = this.config!;
    const key = `row_${Date.now().toString(36)}_${c.menu_rows.length}`;
    const source = c.menu_rows.find(row => row.key === c.default_row)!;
    c.menu_rows.push({ key, name: '', kind: source.kind, split_to: source.split_to });
    for (const table of this.rowTables(c)) table[key] = JSON.parse(JSON.stringify(table[source.key]));
    this.changed();
  }

  /** The menus of a deleted row go back to the default row. */
  removeMenuRow(row: MenuCalculationRow): void {
    const c = this.config!;
    if (row.key === c.default_row) return;
    c.menu_rows = c.menu_rows.filter(item => item !== row);
    for (const table of this.rowTables(c)) delete table[row.key];
    for (const other of c.menu_rows) if (other.split_to === row.key) other.split_to = '';
    for (const menu of this.menusOf(row)) menu.row = '';
    this.changed();
  }

  kindChanged(row: MenuCalculationRow): void {
    if (row.kind !== 'shabbat') row.split_to = '';
    this.changed();
  }

  private changedLinks(): Record<number, string> {
    return Object.fromEntries(this.menus.filter(menu => menu.row !== this.savedLinks[menu.id]).map(menu => [menu.id, menu.row]));
  }

  addSweetDish(): void {
    this.config!.sweet_dishes.push({ key: '', name: '', dish_ids: [], portions_per_unit: 0 });
    this.changed();
  }

  dishName(id: number): string {
    return this.dishNames.get(id) ?? '';
  }

  addDishTo(row: SweetDishRule, dishId: number | null): void {
    if (dishId == null || row.dish_ids.includes(dishId)) return;
    row.dish_ids = [...row.dish_ids, dishId];
    this.changed();
  }

  removeDishFrom(row: SweetDishRule, dishId: number): void {
    row.dish_ids = row.dish_ids.filter(id => id !== dishId);
    this.changed();
  }

  /** The menus whose own amount wins over this row, with the dishes it is about; empty when there are none. */
  menuAmounts(row: SweetDishRule): string {
    return (this.usage?.menu_amounts ?? []).filter(item => row.dish_ids.includes(item.dish_id))
      .map(item => `${this.dishName(item.dish_id)} (${item.menus.join(', ')})`).join(', ');
  }

  meatDishes(key: string): string {
    return (this.usage?.meat_dishes[key] ?? []).join(', ');
  }

  addGarnish(): void {
    this.config!.garnishes.push({ key: '', name: '', factor: 0, divisor: 8, unit: 'גרם', group: 'תוספות ורטבים', audience_fraction: 1, product_id: null });
    this.changed();
  }

  // ── fixed items ──
  itemsOf(group: FixedItemGroup): FixedItemRule[] {
    return this.config!.fixed_items.filter(item => item.group === group);
  }

  trackByItem<T>(_: number, item: T): T {
    return item;
  }

  addFixed(group: FixedItemGroup): void {
    this.config!.fixed_items.push({ key: '', group, name: '', quantity: 1, unit: 'יחידות', basis: group === 'waiter_each' ? 'waiter' : 'event',
      per: 1, menus: [], menu_ids: [], dish_ids: [], keywords: '', kosher: [], product_id: null, tool_id: null, notes: '' });
    this.changed();
  }

  removeFixed(item: FixedItemRule): void {
    this.config!.fixed_items = this.config!.fixed_items.filter(row => row !== item);
    this.open.delete(item);
    this.changed();
  }

  // ── links to the stock ──
  linkOf(item: FixedItemRule): string | null {
    return item.product_id ? `p${item.product_id}` : item.tool_id ? `t${item.tool_id}` : null;
  }

  setLink(item: FixedItemRule, value: string | null): void {
    const id = value ? Number(value.slice(1)) : null;
    item.product_id = value?.startsWith('p') ? id : null;
    item.tool_id = value?.startsWith('t') ? id : null;
    const linked = this.linked(item);
    if (linked) {
      item.name = linked.name;
      if (!this.unitsOfStock(item, linked).includes(item.unit)) item.unit = linked.unit;
    }
    this.changed();
  }

  private linked(item: { product_id?: number | null; tool_id?: number | null }): StockItem | undefined {
    return item.product_id ? this.products.find(row => row.id === item.product_id)
      : item.tool_id ? this.tools.find(row => row.id === item.tool_id) : undefined;
  }

  /** The units that can be taken from the stock of this item. */
  private unitsOfStock(item: { tool_id?: number | null }, linked: StockItem): string[] {
    if (item.tool_id || linked.unit === 'יחידות') return ['יחידות', 'חבילה'];
    const same = [['גרם', 'ק"ג'], ['מ"ל', 'ליטר']].find(units => units.includes(linked.unit));
    return same || [linked.unit];
  }

  unitsOf(item: FixedItemRule): string[] {
    const linked = this.linked(item);
    const units = linked ? this.unitsOfStock(item, linked) : this.allUnits;
    return units.includes(item.unit) ? units : [...units, item.unit]; // what was saved is never lost
  }

  unitProblem(item: { unit: string; product_id?: number | null; tool_id?: number | null }): string | null {
    const linked = this.linked(item);
    return !linked || item.tool_id || this.unitsOfStock(item, linked).includes(item.unit.replace(/״/g, '"')) ? null
      : `במלאי המוצר נמדד ב"${linked.unit}". בלי המרה ביניהן הכמות לא תרד מהמלאי.`;
  }

  unlinkedOf(group: FixedItemGroup): number {
    return this.itemsOf(group).filter(item => !this.linkOf(item) && item.name).length;
  }

  get unlinkedGarnishes(): number {
    return this.config!.garnishes.filter(item => !item.product_id).length;
  }

  garnishLinked(item: GarnishRule): void {
    const linked = this.linked(item);
    if (linked && !item.name.trim()) item.name = linked.name;
    this.changed();
  }

  /** The row in words, e.g. "6 יחידות לכל שולחן". */
  describe(item: FixedItemRule): string {
    const [one, many] = { event: ['לאירוע', ''], table: ['לכל שולחן', 'שולחנות'], waiter: ['לכל מלצר', 'מלצרים'], guest: ['לכל סועד', 'סועדים'],
      beyond_setting: ['לכל סועד שלא עורכים לו מקום', 'סועדים שלא עורכים להם מקום'] }[item.basis];
    return `יוצא: ${item.quantity ?? 0} ${item.unit} ${item.basis === 'event' || item.per === 1 ? one : `לכל ${item.per ?? 0} ${many}`}`;
  }

  /** An item that is not in the stock yet: opens it there with amount 0, and links it. */
  createInStock(item: FixedItemRule): void {
    if (this.creating) return;
    this.creating = true;
    const asProduct = item.group === 'extras';
    const unit = this.allUnits.includes(item.unit) ? item.unit : 'יחידות';
    const created: Observable<{ id: number; name: string }> = asProduct
      ? this.productService.createProduct({ name: item.name.trim(), unit, quantity_in_stock: 0 } as ProductCreate)
      : this.toolService.createTool({ name: item.name.trim(), category: 'כלי הגשה', sub_category: item.group === 'spare' ? 'חד פעמי' : 'אמיתי', quantity_in_stock: 0 });
    created.pipe(takeUntil(this.destroy$)).subscribe({
      next: ({ id, name }) => {
        this.creating = false;
        (asProduct ? this.products : this.tools).push({ id, name, unit: asProduct ? unit : 'יחידות' });
        this.refreshLinkOptions();
        this.setLink(item, `${asProduct ? 'p' : 't'}${id}`);
        this.messages.add({ severity: 'success', summary: `${name} נוסף ${asProduct ? 'למוצרים' : 'לכלים'}`, detail: 'הכמות במלאי היא 0. צריך לעדכן אותה שם, ולשמור כאן את הקישור.' });
        this.cdr.markForCheck();
      },
      error: error => {
        this.creating = false;
        this.messages.add({ severity: 'error', summary: 'הפריט לא נוסף למלאי', detail: apiErrorMessage(error, 'אפשר לנסות שוב') });
        this.cdr.markForCheck();
      },
    });
  }

  basisChanged(item: FixedItemRule): void {
    if (item.basis === 'event') item.per = 1;
    this.changed();
  }

  toggle(item: FixedItemRule): void {
    if (!this.open.delete(item)) this.open.add(item);
  }

  /** An empty list means every menu, also one that is added in the future. */
  setMenu(item: FixedItemRule, key: string, on: boolean): void {
    const all = this.menuKinds.map(menu => menu.key);
    const chosen = new Set(item.menus.length ? item.menus : all);
    if (on) chosen.add(key); else chosen.delete(key);
    if (!chosen.size) {
      this.messages.add({ severity: 'warn', summary: 'צריך לפחות סוג תפריט אחד', detail: 'כדי שהפריט לא ייצא בכלל, אפשר למחוק אותו.' });
      item.menus = [...item.menus];
      return;
    }
    item.menus = chosen.size === all.length ? [] : all.filter(menu => chosen.has(menu));
    this.changed();
  }

  /** Fills the open tab with the original numbers; nothing is saved until the save button. */
  restoreDefaults(): void {
    const original = JSON.parse(JSON.stringify(this.defaults)) as CalculationConfig;
    // The rows and their menus stay; each row gets the original numbers of the same row, or of its kind.
    const { menu_rows, default_row } = this.config!;
    const tables = this.rowTables(original).map(table => ({ table, values: { ...table } }));
    for (const { table, values } of tables) {
      for (const key of Object.keys(table)) delete table[key];
      for (const row of menu_rows) table[row.key] = JSON.parse(JSON.stringify(values[row.key] ?? values[row.kind]));
    }
    // The product links are not numbers, so they stay too.
    for (const item of original.drinks.items) item.product_id = this.config!.drinks.items.find(row => row.key === item.key)?.product_id ?? null;
    original.rolls.product_id = this.config!.rolls.product_id;
    original.crackers.product_id = this.config!.crackers.product_id;
    for (const section of TAB_SECTIONS[this.tab]) (this.config as any)[section] = original[section];
    this.config!.menu_rows = menu_rows;
    this.config!.default_row = default_row;
    this.changed();
  }

  /** The first field that was left empty, or null. */
  private missing(): string | null {
    const c = this.config!;
    const named = [...c.menu_rows, ...c.drinks.items, ...c.sweet_dishes, ...c.garnishes, ...c.meat, ...c.fixed_items];
    if (c.fixed_items.some(row => !row.name.trim())) return 'יש פריט קבוע שלא נבחר לו מוצר או כלי';
    if (named.some(row => !row.name.trim())) return 'יש שורה בלי שם';
    const empty = (value: unknown): boolean => value !== null && typeof value === 'object'
      ? Object.entries(value as object).some(([key, inner]) => !['product_id', 'tool_id'].includes(key) && empty(inner)) : value === null;
    return empty(c) ? 'יש מספר שנשאר ריק' : null;
  }

  save(): void {
    if (!this.config || this.saving) return;
    if (this.config.meat.some(row => row.portions_per_unit === 0)) {
      this.messages.add({ severity: 'warn', summary: 'בסוג בשר צריך לכתוב לכמה סועדים מספיקה יחידה אחת', detail: 'המספר חייב להיות גדול מ־0.' });
      return;
    }
    const problem = this.missing();
    if (problem) {
      this.messages.add({ severity: 'warn', summary: problem, detail: problem.includes('מספר') ? 'אפשר לכתוב 0.' : undefined });
      return;
    }
    this.saving = true;
    this.api.save(this.config, this.changedLinks()).pipe(takeUntil(this.destroy$)).subscribe({
      next: response => {
        this.saving = false;
        this.apply(response);
        this.loadUsage();
        this.messages.add({ severity: 'success', summary: 'ההגדרות נשמרו',
          detail: response.updated_drafts ? `עודכנו ${response.updated_drafts} טיוטות.` : 'אין טיוטות לעדכון.' });
      },
      error: error => {
        this.saving = false;
        this.messages.add({ severity: 'error', summary: 'ההגדרות לא נשמרו', detail: apiErrorMessage(error, 'השמירה נכשלה') });
        this.cdr.markForCheck();
      },
    });
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }
}
