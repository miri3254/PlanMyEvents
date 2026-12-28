import { ChangeDetectorRef, Component, OnDestroy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { EMPTY, Subject, catchError, debounceTime, switchMap, takeUntil } from 'rxjs';
import { ButtonModule } from 'primeng/button';
import { InputNumberModule } from 'primeng/inputnumber';
import { InputTextModule } from 'primeng/inputtext';
import { SelectModule } from 'primeng/select';
import { MessageService } from 'primeng/api';
import { ApiDessertService } from '../../services/api-dessert.service';
import { ApiProductService } from '../../services/api-product.service';
import { apiErrorMessage } from '../../core/utils/api-error.util';
import { DessertConfig, DessertItem, DessertPricingMode, DessertSet, DessertSetItem, DessertSetPreview } from '../../core/models/api.models';

/**
 * Settings → "קינוחים" (user 2026-12-26): which desserts exist, the sets and the percent of all the desserts that
 * each one is (user 2026-12-28), and what the client pays. The server computes; a save reaches every draft with desserts, approved events keep their own copy.
 */
@Component({
  selector: 'app-dessert-settings',
  standalone: true,
  imports: [CommonModule, FormsModule, ButtonModule, InputNumberModule, InputTextModule, RouterLink, SelectModule],
  template: `
  <div class="ds" dir="rtl">
    <p *ngIf="!config && !loadFailed">טוען...</p>
    <p *ngIf="loadFailed">טעינת הקינוחים נכשלה. <button type="button" class="ds-link" (click)="load()">לנסות שוב</button></p>

    <ng-container *ngIf="config">
      <section class="ds-card">
        <h3>סטים של קינוחים</h3>
        <p class="ds-hint">סט הוא הקינוחים שיוצאים יחד לאירוע. האחוז הוא החלק של הקינוח מסך הקינוחים באירוע (הסך נקבע לפי הכמות לסועד), והכמות תמיד מעוגלת למעלה.
          קינוח בלי אחוז מקבל חלק שווה ממה שנשאר מהסך הכול. באירוע בוחרים סט, ואפשר לשנות בו כל כמות.</p>

        <div class="ds-sets" role="tablist" aria-label="סטים">
          <button type="button" role="tab" *ngFor="let set of config.sets" [class.active]="set === current"
            [attr.aria-selected]="set === current" (click)="current = set">
            <i class="pi pi-star-fill" *ngIf="set.is_default" aria-label="הסט הרגיל"></i> {{ set.name || 'סט בלי שם' }}</button>
          <p-button label="סט חדש" icon="pi pi-plus" size="small" [outlined]="true" (onClick)="addSet()"></p-button>
        </div>

        <div class="ds-set" *ngIf="current as set">
          <div class="ds-set-head">
            <label class="ds-field ds-set-name"><span>שם הסט</span>
              <input pInputText maxlength="100" [(ngModel)]="set.name" (ngModelChange)="changed()"></label>
            <label class="ds-check"><input type="radio" name="default-set" [checked]="set.is_default" (change)="makeDefault(set)"> הסט הרגיל, נבחר לבד באירוע חדש</label>
            <p-button *ngIf="config.sets.length > 1" label="מחיקת הסט" icon="pi pi-trash" severity="danger" size="small" [text]="true" (onClick)="removeSet(set)"></p-button>
          </div>
          <div class="ds-table">
            <div class="ds-row ds-head">
              <span>קינוח</span><span>אחוז מסך הקינוחים</span>
              <label class="ds-guests">כמות ל־<input type="number" min="0" max="100000" [(ngModel)]="guests" (ngModelChange)="refreshPreview()" aria-label="מספר סועדים לדוגמה"> סועדים</label>
            </div>
            <div class="ds-row" *ngFor="let item of config.items" [class.off]="!entry(set, item)">
              <label class="ds-check"><input type="checkbox" [ngModel]="!!entry(set, item)" (ngModelChange)="toggle(set, item, $event)"> {{ item.name || 'קינוח בלי שם' }}</label>
              <ng-container *ngIf="entry(set, item) as chosen; else notChosen">
                <p-inputNumber [(ngModel)]="chosen.percent" (ngModelChange)="changed()" [min]="0" [max]="100" [maxFractionDigits]="1" suffix="%"
                  placeholder="חלק שווה" [ariaLabel]="'אחוז ' + item.name" inputStyleClass="ds-number"></p-inputNumber>
                <strong class="ds-quantity">{{ quantity(set, item) ?? '—' }}</strong>
              </ng-container>
              <ng-template #notChosen><span class="ds-none">לא בסט</span><span></span></ng-template>
            </div>
            <div class="ds-row ds-total"><span>סך הכול</span><span class="ds-over" role="alert">{{ percentSum(set) > 100 ? 'האחוזים מגיעים ל־' + percentSum(set) + '%' : '' }}</span><strong class="ds-quantity">{{ total(set) ?? '—' }}</strong></div>
          </div>
        </div>
      </section>

      <section class="ds-card">
        <h3>רשימת הקינוחים</h3>
        <p class="ds-hint">כל קינוח הוא מוצר מהמלאי. הכמות באירוע יורדת מהמוצר ונכנסת לרשימת הקניות. העלות שלך נלקחת ממחיר המוצר במלאי ונכנסת לרווח המוערך. היא לא משנה את המחיר ללקוח.</p>
        <p *ngIf="!config.items.length">אין קינוחים ברשימה. בוחרים מוצר בשורה שלמטה.</p>
        <div class="ds-item" *ngFor="let item of config.items; let i = index">
          <label class="ds-field ds-product"><span>מוצר מהמלאי</span>
            <p-select [options]="optionsFor(item)" optionLabel="name" optionValue="id" [ngModel]="item.product_id" (ngModelChange)="link(item, $event)"
              [filter]="true" filterBy="name" placeholder="בחירת מוצר" emptyFilterMessage="לא נמצא מוצר" emptyMessage="אין עדיין מוצרים" appendTo="body" [ariaLabel]="'המוצר של ' + item.name"></p-select>
            <small class="ds-unlinked" *ngIf="!item.product_id"><strong>{{ item.name }}</strong> לא מקושר למוצר: לא יורד מהמלאי ולא נכנס לעלות</small>
            <small class="ds-unlinked" *ngIf="stockProblem(item) as problem">{{ problem }}</small></label>
          <label class="ds-field" *ngIf="hasOwnAmounts"><span>כמות משלו לסועד</span>
            <p-inputNumber [(ngModel)]="item.units_per_guest" (ngModelChange)="changed()" [min]="0" [max]="100" [maxFractionDigits]="3"
              placeholder="חלק שווה" inputStyleClass="ds-number"></p-inputNumber></label>
          <label class="ds-field" *ngIf="config.pricing_mode === 'per_unit'"><span>מחיר ליחידה (₪)</span>
            <p-inputNumber [(ngModel)]="item.client_price" (ngModelChange)="changed()" [min]="0" [maxFractionDigits]="2"
              inputStyleClass="ds-number"></p-inputNumber></label>
          <p-button icon="pi pi-trash" severity="danger" [text]="true" [ariaLabel]="'הסרת ' + item.name" (onClick)="remove(i)"></p-button>
        </div>
        <div class="ds-add">
          <label class="ds-field ds-product"><span>הוספת קינוח מהמלאי</span>
            <p-select [options]="freeProducts" optionLabel="name" optionValue="id" [(ngModel)]="newProduct" (ngModelChange)="add()" [filter]="true" filterBy="name"
              placeholder="בחירת מוצר" emptyFilterMessage="לא נמצא מוצר" emptyMessage="אין מוצרים להוספה" appendTo="body" ariaLabel="הוספת קינוח מהמלאי"></p-select>
            <small>קינוח שלא ברשימה מוסיפים קודם במסך <a routerLink="/products">המוצרים</a>, ביחידת מידה "יחידות".</small></label>
        </div>
      </section>

      <section class="ds-card">
        <h3>כמות ומחיר</h3>
        <div class="ds-fields">
          <label class="ds-field">
            <span>כמה קינוחים לסועד, בסך הכול</span>
            <p-inputNumber [(ngModel)]="config.per_guest" (ngModelChange)="changed()" [min]="0" [max]="100" [maxFractionDigits]="2"
              inputStyleClass="ds-number"></p-inputNumber>
            <small>מתחלק בין הקינוחים שאין להם אחוז</small>
          </label>
          <label class="ds-field">
            <span>איך הלקוח משלם</span>
            <p-select [options]="pricingOptions" optionLabel="label" optionValue="value" [(ngModel)]="config.pricing_mode"
              (ngModelChange)="changed()" appendTo="body" styleClass="ds-mode"></p-select>
            <small>{{ pricingHint }}</small>
          </label>
          <label class="ds-field" *ngIf="config.pricing_mode === 'per_guest' || config.pricing_mode === 'per_event'">
            <span>{{ config.pricing_mode === 'per_guest' ? 'מחיר לסועד (₪)' : 'מחיר לאירוע (₪)' }}</span>
            <p-inputNumber [(ngModel)]="config.price" (ngModelChange)="changed()" [min]="0" [maxFractionDigits]="2"
              inputStyleClass="ds-number"></p-inputNumber>
          </label>
        </div>
      </section>

      <div class="ds-save" *ngIf="dirty">
        <span class="ds-dirty">יש שינויים שלא נשמרו. השמירה מעדכנת גם את הטיוטות; אירוע מאושר נשאר כמו שאושר.</span>
        <p-button label="ביטול השינויים" severity="secondary" [text]="true" [disabled]="saving" (onClick)="load()"></p-button>
        <p-button label="שמירת הקינוחים" icon="pi pi-save" [loading]="saving" (onClick)="save()"></p-button>
      </div>
    </ng-container>
  </div>`,
  styles: [`
    .ds { display: grid; gap: 1rem; }
    .ds-card { min-width: 0; padding: 1.25rem 1.4rem; border: 1px solid var(--border); border-radius: var(--radius-lg);
      background: var(--card-bg); box-shadow: var(--shadow-xs); }
    .ds-hint, .ds small, .ds-none { color: var(--muted-foreground); }
    .ds-hint { max-width: 75ch; margin: .3rem 0 1rem; font-size: .92rem; line-height: 1.55; }
    .ds-field { display: flex; flex-direction: column; gap: .3rem; max-width: 20rem; }
    .ds-field > span { font-size: .85rem; font-weight: 600; color: var(--muted-foreground); }
    .ds-fields { display: flex; flex-wrap: wrap; gap: 1rem 2rem; margin-top: 1rem; }
    .ds-sets { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem; margin-bottom: .9rem; }
    .ds-sets button.active.active { border-color: var(--primary); background: var(--primary-light); color: var(--primary-text); }
    .ds-sets .pi-star-fill { font-size: .75rem; color: var(--primary); }
    .ds-set-head { display: flex; flex-wrap: wrap; align-items: flex-end; gap: .75rem 1.5rem; margin-bottom: .9rem; }
    .ds-set-head p-button { margin-inline-start: auto; }
    .ds-set-name { flex: 0 1 16rem; }
    .ds-check { display: inline-flex; align-items: center; gap: .55rem; min-height: var(--control-h-sm); cursor: pointer; }
    .ds-table { max-width: 46rem; border: 1px solid var(--border); border-radius: var(--radius-md); overflow: hidden; }
    .ds-row { display: grid; grid-template-columns: minmax(0, 1fr) 9rem 12rem; align-items: center; gap: 1rem; min-height: 3.1rem;
      padding: .3rem 1rem; border-top: 1px solid var(--border); }
    .ds-row.off { color: var(--muted-foreground); background: var(--surface-sunken); }
    .ds-head { border-top: 0; background: var(--table-header-bg); font-size: .88rem; font-weight: 700; }
    .ds-over { color: var(--danger-dark); font-size: .85rem; }
    .ds-total { background: var(--primary-tint); font-weight: 700; }
    .ds-guests { display: inline-flex; align-items: center; gap: .35rem; white-space: nowrap; }
    .ds-guests input { width: 4.6rem; padding-inline: .4rem; text-align: center; }
    .ds-quantity { font-size: 1.05rem; }
    .ds-item { display: flex; flex-wrap: wrap; align-items: flex-end; gap: .75rem; padding: .6rem 0; border-top: 1px solid var(--border); }
    .ds-product { flex: 1 1 18rem; max-width: 26rem; min-width: 0; }
    .ds small.ds-unlinked { color: var(--warning-dark); }
    .ds-add { display: flex; flex-wrap: wrap; align-items: center; gap: .75rem; padding-top: .9rem; border-top: 1px dashed var(--border); }
    .ds-save { position: sticky; bottom: 0; z-index: 3; display: flex; flex-wrap: wrap; align-items: center; gap: .75rem; padding: .75rem 1.1rem;
      border: 1px solid var(--primary-border); border-radius: var(--radius-lg); background: var(--card-bg); box-shadow: var(--shadow-md); }
    .ds-dirty { flex: 1 1 14rem; color: var(--warning-dark); }
    .ds-link { border: 0; background: transparent; color: var(--primary-text); text-decoration: underline; cursor: pointer; }
    :host ::ng-deep .ds-number { width: 8rem; }
    :host ::ng-deep .ds-mode { min-width: 14rem; }
    :host ::ng-deep .ds-product .p-select { width: 100%; }
    @media (max-width: 640px) {
      .ds-card { padding: 1rem; }
      .ds-row { grid-template-columns: minmax(0, 1fr) 6.5rem 3rem; gap: .5rem; padding-inline: .6rem; }
      .ds-head { grid-template-columns: 1fr auto; }
      .ds-head .ds-guests { grid-column: 1 / -1; }
      :host ::ng-deep .ds-row .ds-number { width: 6.5rem; }
    }
  `]
})
export class DessertSettingsComponent implements OnInit, OnDestroy {
  config: DessertConfig | null = null;
  /** The set that is open for editing; one of config.sets. */
  current: DessertSet | null = null;
  products: { id: number; name: string; unit: string }[] = [];
  freeProducts: { id: number; name: string; unit: string }[] = []; // not a dessert yet
  newProduct: number | null = null;
  dirty = false;
  saving = false;
  loadFailed = false;
  /** The example the quantities are shown for. The server computes them, also before saving. */
  guests: number | null = 100;
  hasOwnAmounts = false; // desserts from before the percentages, with an amount of their own
  private preview: DessertSetPreview[] = [];
  private newId = 0; // temporary ids are negative; the server replaces them on save
  private readonly previewAsked = new Subject<void>();
  readonly pricingOptions: { value: DessertPricingMode; label: string; hint: string }[] = [
    { value: 'included', label: 'כלול במחיר התפריט', hint: 'הלקוח לא מחויב בנפרד על קינוחים' },
    { value: 'per_guest', label: 'מחיר לסועד', hint: 'מתווסף למחיר האירוע לפי מספר הסועדים' },
    { value: 'per_unit', label: 'מחיר ליחידה', hint: 'לכל קינוח מחיר משלו, כפול הכמות שלו באירוע' },
    { value: 'per_event', label: 'מחיר קבוע לאירוע', hint: 'סכום אחד, בלי קשר למספר הסועדים' },
  ];
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly desserts: ApiDessertService,
    private readonly productService: ApiProductService,
    private readonly messages: MessageService,
    private readonly cdr: ChangeDetectorRef,
  ) {}

  get pricingHint(): string {
    return this.pricingOptions.find(option => option.value === this.config?.pricing_mode)?.hint || '';
  }

  ngOnInit(): void {
    this.previewAsked.pipe(
      debounceTime(250),
      switchMap(() => this.config
        ? this.desserts.preview(this.payload(), Math.max(0, Math.round(this.guests || 0))).pipe(catchError(() => EMPTY)) // half-typed values
        : EMPTY),
      takeUntil(this.destroy$),
    ).subscribe(preview => { this.preview = preview; this.cdr.markForCheck(); });
    this.load();
    this.productService.getProducts({ limit: 200 } as any).pipe(takeUntil(this.destroy$)).subscribe({
      next: page => { this.products = page.items.map(({ id, name, unit }) => ({ id, name, unit: unit || 'יחידות' }))
        .sort((a, b) => a.name.localeCompare(b.name, 'he')); this.refreshFree(); this.cdr.markForCheck(); },
      error: () => this.messages.add({ severity: 'warn', summary: 'רשימת המוצרים לא נטענה' }),
    });
  }

  load(): void {
    this.loadFailed = false;
    this.desserts.getConfig().pipe(takeUntil(this.destroy$)).subscribe({
      next: config => {
        this.apply(config);
        this.cdr.markForCheck();
      },
      error: () => { this.loadFailed = !this.config; this.cdr.markForCheck(); },
    });
  }

  private apply(config: DessertConfig): void {
    const open = this.current && (config.sets.find(set => set.id === this.current!.id) || config.sets.find(set => set.name === this.current!.name));
    this.config = config;
    this.current = open || config.sets.find(set => set.is_default) || config.sets[0] || null;
    this.hasOwnAmounts = config.items.some(item => item.units_per_guest != null);
    this.dirty = false;
    this.refreshFree();
    this.refreshPreview();
  }

  changed(): void {
    this.dirty = true;
    this.refreshFree();
    this.refreshPreview();
  }

  refreshPreview(): void {
    this.previewAsked.next();
  }

  // ── sets ──
  entry(set: DessertSet, item: DessertItem): DessertSetItem | undefined {
    return set.items.find(row => row.dessert_id === item.id);
  }

  quantity(set: DessertSet, item: DessertItem): number | undefined {
    return this.preview.find(row => row.set_id === set.id)?.quantities[item.id!];
  }

  percentSum(set: DessertSet): number {
    return Math.round(set.items.reduce((sum, item) => sum + (item.percent ?? 0), 0) * 10) / 10;
  }

  total(set: DessertSet): number | undefined {
    return this.preview.find(row => row.set_id === set.id)?.total;
  }

  toggle(set: DessertSet, item: DessertItem, chosen: boolean): void {
    set.items = set.items.filter(row => row.dessert_id !== item.id);
    if (chosen) set.items.push({ dessert_id: item.id!, percent: null });
    this.changed();
  }

  makeDefault(set: DessertSet): void {
    this.config!.sets.forEach(row => (row.is_default = row === set));
    this.changed();
  }

  addSet(): void {
    const names = new Set(this.config!.sets.map(set => set.name));
    let number = this.config!.sets.length + 1;
    while (names.has(`סט ${number}`)) number++;
    this.current = { id: --this.newId, name: `סט ${number}`, is_default: false, items: [] };
    this.config!.sets.push(this.current);
    this.changed();
  }

  removeSet(set: DessertSet): void {
    this.config!.sets = this.config!.sets.filter(row => row !== set);
    if (set.is_default) this.config!.sets[0].is_default = true;
    this.current = this.config!.sets.find(row => row.is_default) || this.config!.sets[0];
    this.changed();
  }

  // ── the list ──
  /** A product can be one dessert only. */
  private refreshFree(): void {
    const taken = new Set((this.config?.items || []).map(item => item.product_id));
    this.freeProducts = this.products.filter(product => !taken.has(product.id));
    this.options.clear();
  }

  private readonly options = new Map<DessertItem, { id: number; name: string }[]>();
  optionsFor(item: DessertItem): { id: number; name: string }[] {
    let options = this.options.get(item);
    if (!options) {
      const own = this.products.find(product => product.id === item.product_id);
      this.options.set(item, options = own ? [own, ...this.freeProducts] : this.freeProducts);
    }
    return options;
  }

  link(item: DessertItem, productId: number | null): void {
    const product = this.products.find(row => row.id === productId);
    if (!product) return;
    item.product_id = product.id;
    item.name = product.name;
    this.changed();
  }

  stockProblem(item: DessertItem): string | null {
    const unit = this.products.find(row => row.id === item.product_id)?.unit;
    return !unit || unit === 'יחידות' ? null : `במלאי המוצר נמדד ב"${unit}". קינוחים נספרים ביחידות, ולכן הכמות והעלות לא ייכנסו.`;
  }

  add(): void {
    const product = this.products.find(row => row.id === this.newProduct);
    if (!product || !this.config) return;
    const item: DessertItem = { id: --this.newId, name: product.name, product_id: product.id, units_per_guest: null, client_price: 0, is_default: true };
    this.config.items.push(item);
    this.current?.items.push({ dessert_id: item.id!, percent: null }); // joins the set that is open
    this.changed();
    setTimeout(() => { this.newProduct = null; this.cdr.markForCheck(); }); // the list closes first
  }

  remove(index: number): void {
    const [removed] = this.config!.items.splice(index, 1);
    this.config!.sets.forEach(set => (set.items = set.items.filter(row => row.dessert_id !== removed.id)));
    this.changed();
  }

  private payload(): DessertConfig {
    const config = this.config!;
    return {
      ...config,
      per_guest: config.per_guest ?? 0,
      price: config.price ?? 0,
      items: config.items.map(item => ({ ...item, client_price: item.client_price ?? 0 })),
    };
  }

  save(): void {
    if (!this.config || this.saving) return;
    if (this.config.items.some(item => !item.name.trim())) {
      this.messages.add({ severity: 'warn', summary: 'יש קינוח בלי שם' });
      return;
    }
    if (this.config.sets.some(set => !set.name.trim())) {
      this.messages.add({ severity: 'warn', summary: 'יש סט בלי שם' });
      return;
    }
    this.saving = true;
    this.desserts.saveConfig(this.payload()).pipe(takeUntil(this.destroy$)).subscribe({
      next: config => {
        this.apply(config);
        this.saving = false;
        const drafts = config.updated_drafts || 0;
        this.messages.add({ severity: 'success', summary: 'הקינוחים נשמרו',
          detail: drafts === 1 ? 'טיוטה אחת עם קינוחים חושבה מחדש' : drafts ? `${drafts} טיוטות עם קינוחים חושבו מחדש` : undefined });
        this.cdr.markForCheck();
      },
      error: error => {
        this.saving = false;
        this.messages.add({ severity: 'error', summary: 'הקינוחים לא נשמרו', detail: apiErrorMessage(error, 'יש לבדוק את הערכים ולנסות שוב') });
        this.cdr.markForCheck();
      },
    });
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }
}
