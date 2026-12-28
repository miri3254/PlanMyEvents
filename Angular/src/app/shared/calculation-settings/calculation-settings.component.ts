import { ChangeDetectorRef, Component, EventEmitter, Input, OnDestroy, OnInit, Output } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Subject, takeUntil } from 'rxjs';
import { ButtonModule } from 'primeng/button';
import { SelectModule } from 'primeng/select';
import { MessageService } from 'primeng/api';
import {
  CalculationConfig, CalculationConfigResponse, CalculationProfile, CalculationUsage, FixedItemGroup, FixedItemRule, ProfileAmounts,
  RoundingKey, RoundingMode, SweetDishRule,
} from '../../core/models/api.models';
import { apiErrorMessage } from '../../core/utils/api-error.util';
import { ApiCalculationSettingsService } from '../../services/api-calculation-settings.service';
import { ApiProductService } from '../../services/api-product.service';

export type CalculationTab = 'waiters' | 'portions' | 'drinks' | 'sweet' | 'garnish' | 'fixed' | 'rounding' | 'prices' | 'events' | 'stock' | 'display';
/** The parts of the numbers in each tab: what "original numbers" restores, and what counts as a change in it. */
const TAB_SECTIONS: Record<CalculationTab, (keyof CalculationConfig)[]> = {
  waiters: ['tables', 'waiters'],
  portions: ['portions'],
  drinks: ['drinks', 'rolls', 'tablecloths', 'crackers', 'serving_texts'],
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
  imports: [CommonModule, FormsModule, ButtonModule, SelectModule],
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
  products: { id: number; name: string }[] = [];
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
  readonly waiterRows: { key: 'regular' | 'shabbat'; label: string }[] = [
    { key: 'regular', label: 'אירוע רגיל ושולחן מתוק' }, { key: 'shabbat', label: 'שבת' },
  ];
  readonly profileRows: { label: string; hint: string; values: (config: CalculationConfig) => ProfileAmounts }[] = [
    { label: 'לחמניות לסועד', hint: '', values: c => c.rolls.per_portion },
    { label: 'מפה אחת לכל כמה סועדים', hint: '', values: c => c.tablecloths.portions_per_cloth },
    { label: 'להכפיל את המפות פי', hint: 'למשל 2 כשיש שתי סעודות', values: c => c.tablecloths.multipliers },
    { label: 'חבילת מציות לכל כמה סועדים', hint: '0 = בלי מציות', values: c => c.crackers.portions_per_pack },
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
    { key: 'extras', label: 'תוספות וציוד נלווה', hint: 'יוצאים לכל אירוע לפי המספרים כאן, ומופיעים באירוע, ברשימת הקניות ובדפים. כשיש במלאי מוצר באותו שם, או מוצר שמקשרים כאן, הכמות יורדת ממנו.' },
    { key: 'spare', label: 'ספייר', hint: 'ציוד פשוט שיוצא לביטחון. בתפריט מגשים הספייר נקבע בנושא "עריכת שולחן לסועד".' },
    { key: 'waiter_event', label: 'כלי מלצר לאירוע', hint: 'יוצאים פעם אחת לאירוע וחוזרים אחריו.' },
    { key: 'waiter_each', label: 'כלי מלצר לכל מלצר', hint: 'נספרים לפי מספר המלצרים באירוע.' },
  ];
  readonly bases: { key: FixedItemRule['basis']; label: string }[] = [
    { key: 'event', label: 'אירוע' }, { key: 'table', label: 'שולחנות' }, { key: 'waiter', label: 'מלצרים' },
    { key: 'guest', label: 'סועדים' }, { key: 'beyond_setting', label: 'סועדים מעבר לערוכים' },
  ];
  readonly menuKinds = [
    { key: 'regular', label: 'רגיל' }, { key: 'sweet', label: 'שולחן מתוק' }, { key: 'shabbat', label: 'שבת' }, { key: 'tray', label: 'מגשים' },
  ];
  readonly units = ['יחידות', 'חבילה', 'גליל', 'גרם', 'ק"ג', 'מ"ל', 'ליטר'];
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly api: ApiCalculationSettingsService,
    private readonly productService: ApiProductService,
    private readonly messages: MessageService,
    private readonly cdr: ChangeDetectorRef,
  ) {}

  ngOnInit(): void {
    this.load();
    this.productService.getProducts({ limit: 200 } as any).pipe(takeUntil(this.destroy$)).subscribe({
      next: page => { this.products = page.items.map(({ id, name }) => ({ id, name })); this.cdr.markForCheck(); },
      error: () => this.messages.add({ severity: 'warn', summary: 'רשימת המוצרים לא נטענה' }),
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
    this.open.clear();
    this.changed();
    this.cdr.markForCheck();
  }

  /** Compares with what was saved, so putting a number back leaves nothing to save. */
  changed(): void {
    const saved = JSON.parse(this.saved) as CalculationConfig;
    const tabs = CALCULATION_TABS.filter(tab => TAB_SECTIONS[tab].some(section =>
      JSON.stringify(saved[section]) !== JSON.stringify(this.config![section])));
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
      portions_per_bottle: { regular: 0, sweet: 0, shabbat: 0, shabbat_split: 0 } });
    this.changed();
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
    this.config!.garnishes.push({ key: '', name: '', factor: 0, divisor: 8, unit: 'גרם', group: 'תוספות ורטבים', audience_fraction: 1 });
    this.changed();
  }

  // ── fixed items ──
  itemsOf(group: FixedItemGroup): FixedItemRule[] {
    return this.config!.fixed_items.filter(item => item.group === group);
  }

  trackByItem(_: number, item: FixedItemRule): FixedItemRule {
    return item;
  }

  addFixed(group: FixedItemGroup): void {
    this.config!.fixed_items.push({ key: '', group, name: '', quantity: 1, unit: 'יחידות', basis: group === 'waiter_each' ? 'waiter' : 'event',
      per: 1, menus: [], keywords: '', kosher: [], product_id: null, notes: '' });
    this.changed();
  }

  removeFixed(item: FixedItemRule): void {
    this.config!.fixed_items = this.config!.fixed_items.filter(row => row !== item);
    this.open.delete(item);
    this.changed();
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
    for (const section of TAB_SECTIONS[this.tab]) (this.config as any)[section] = original[section];
    this.changed();
  }

  /** The first field that was left empty, or null. */
  private missing(): string | null {
    const c = this.config!;
    const named = [...c.drinks.items, ...c.sweet_dishes, ...c.garnishes, ...c.meat, ...c.fixed_items];
    if (named.some(row => !row.name.trim())) return 'יש שורה בלי שם';
    const empty = (value: unknown): boolean => value !== null && typeof value === 'object'
      ? Object.entries(value as object).some(([key, inner]) => key !== 'product_id' && empty(inner)) : value === null;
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
      this.messages.add({ severity: 'warn', summary: problem, detail: 'אפשר לכתוב 0.' });
      return;
    }
    this.saving = true;
    this.api.save(this.config).pipe(takeUntil(this.destroy$)).subscribe({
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
