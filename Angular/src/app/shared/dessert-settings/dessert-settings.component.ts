import { ChangeDetectorRef, Component, OnDestroy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Subject, takeUntil } from 'rxjs';
import { ButtonModule } from 'primeng/button';
import { InputNumberModule } from 'primeng/inputnumber';
import { InputTextModule } from 'primeng/inputtext';
import { SelectModule } from 'primeng/select';
import { MessageService } from 'primeng/api';
import { ApiDessertService } from '../../services/api-dessert.service';
import { ApiProductService } from '../../services/api-product.service';
import { apiErrorMessage } from '../../core/utils/api-error.util';
import { DessertConfig, DessertPricingMode } from '../../core/models/api.models';

/**
 * Settings → "קינוחים" (user 2026-12-26): which desserts exist, how many per guest, and what the client
 * pays. The server computes; a save reaches every draft with desserts, approved events keep their own copy.
 */
@Component({
  selector: 'app-dessert-settings',
  standalone: true,
  imports: [CommonModule, FormsModule, ButtonModule, InputNumberModule, InputTextModule, SelectModule],
  template: `
  <div class="ds" dir="rtl">
    <p class="ds-hint">כאן קובעים אילו קינוחים אפשר לבחור באירוע, כמה מחשבים לסועד וכמה הלקוח משלם.
      שינוי מתעדכן באירועים שבטיוטה. אירוע מאושר נשאר עם מה שאושר בו.</p>
    <p *ngIf="!config && !loadFailed">טוען...</p>
    <p *ngIf="loadFailed">טעינת הקינוחים נכשלה. <button type="button" class="ds-link" (click)="load()">לנסות שוב</button></p>

    <ng-container *ngIf="config">
      <div class="ds-fields">
        <label class="ds-field">
          <span>כמה קינוחים לסועד, בסך הכול</span>
          <p-inputNumber [(ngModel)]="config.per_guest" (ngModelChange)="dirty = true" [min]="0" [max]="100" [maxFractionDigits]="2"
            inputStyleClass="ds-number"></p-inputNumber>
          <small>מתחלק שווה בין הקינוחים שנבחרו באירוע</small>
        </label>
        <label class="ds-field">
          <span>איך הלקוח משלם</span>
          <p-select [options]="pricingOptions" optionLabel="label" optionValue="value" [(ngModel)]="config.pricing_mode"
            (ngModelChange)="dirty = true" appendTo="body" styleClass="ds-mode"></p-select>
          <small>{{ pricingHint }}</small>
        </label>
        <label class="ds-field" *ngIf="config.pricing_mode === 'per_guest' || config.pricing_mode === 'per_event'">
          <span>{{ config.pricing_mode === 'per_guest' ? 'מחיר לסועד (₪)' : 'מחיר לאירוע (₪)' }}</span>
          <p-inputNumber [(ngModel)]="config.price" (ngModelChange)="dirty = true" [min]="0" [maxFractionDigits]="2"
            inputStyleClass="ds-number"></p-inputNumber>
        </label>
      </div>

      <h4>הקינוחים</h4>
      <p *ngIf="!config.items.length">אין קינוחים ברשימה. אפשר להוסיף בשורה שלמטה.</p>
      <div class="ds-item" *ngFor="let item of config.items; let i = index">
        <label class="ds-cell ds-name"><span>שם</span>
          <input pInputText maxlength="255" [(ngModel)]="item.name" (ngModelChange)="dirty = true"></label>
        <label class="ds-cell ds-product"><span>מוצר במלאי</span>
          <p-select [options]="products" optionLabel="name" optionValue="id" [(ngModel)]="item.product_id" (ngModelChange)="dirty = true"
            [filter]="true" filterBy="name" [showClear]="true" placeholder="לפי השם" emptyFilterMessage="לא נמצא מוצר" appendTo="body"></p-select></label>
        <label class="ds-cell"><span>כמות משלו לסועד</span>
          <p-inputNumber [(ngModel)]="item.units_per_guest" (ngModelChange)="dirty = true" [min]="0" [max]="100" [maxFractionDigits]="3"
            placeholder="חלק שווה" inputStyleClass="ds-number"></p-inputNumber></label>
        <label class="ds-cell" *ngIf="config.pricing_mode === 'per_unit'"><span>מחיר ליחידה (₪)</span>
          <p-inputNumber [(ngModel)]="item.client_price" (ngModelChange)="dirty = true" [min]="0" [maxFractionDigits]="2"
            inputStyleClass="ds-number"></p-inputNumber></label>
        <label class="ds-check"><input type="checkbox" [(ngModel)]="item.is_default" (ngModelChange)="dirty = true"> מסומן מראש באירוע</label>
        <p-button icon="pi pi-trash" severity="danger" [text]="true" [ariaLabel]="'הסרת ' + item.name" (onClick)="remove(i)"></p-button>
      </div>
      <div class="ds-add">
        <input pInputText maxlength="255" placeholder="שם של קינוח חדש" aria-label="שם של קינוח חדש" [(ngModel)]="newName"
          (keyup.enter)="add(); $event.preventDefault()">
        <p-button label="הוספה" icon="pi pi-plus" [outlined]="true" [disabled]="!newName.trim()" (onClick)="add()"></p-button>
      </div>
      <p class="ds-hint">"כמות משלו לסועד" מיועדת לקינוח שלא מתחלק עם האחרים, והיא מתווספת לסך הכול. למשל 0.1 היא יחידה אחת לכל 10 סועדים.</p>
      <p class="ds-hint">העלות שלך נלקחת ממחיר המוצר במלאי ונכנסת לעלות הייצור ולרווח המוערך. היא לא משנה את המחיר ללקוח.</p>

      <div class="ds-save">
        <p-button label="שמירת הקינוחים" icon="pi pi-save" [loading]="saving" [disabled]="!dirty" (onClick)="save()"></p-button>
        <p-button *ngIf="dirty" label="ביטול השינויים" severity="secondary" [text]="true" [disabled]="saving" (onClick)="load()"></p-button>
        <span *ngIf="dirty" class="ds-dirty">יש שינויים שלא נשמרו</span>
      </div>
    </ng-container>
  </div>`,
  styles: [`
    .ds-hint, .ds small { color: var(--muted-foreground); }
    .ds-fields { display: flex; flex-wrap: wrap; gap: 1rem 1.5rem; margin: 1rem 0; }
    .ds-field, .ds-cell { display: flex; flex-direction: column; gap: .3rem; }
    .ds-field { max-width: 20rem; }
    .ds-cell > span { font-size: .85rem; color: var(--muted-foreground); }
    .ds-item { display: flex; flex-wrap: wrap; align-items: flex-end; gap: .75rem; padding: .75rem; margin-bottom: .5rem;
      border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface-subtle); }
    .ds-name, .ds-product { flex: 1 1 11rem; min-width: 0; }
    .ds-check { display: inline-flex; align-items: center; gap: .4rem; min-height: var(--control-h); }
    .ds-add, .ds-save { display: flex; flex-wrap: wrap; align-items: center; gap: .75rem; margin: .75rem 0; }
    .ds-dirty { color: var(--warning-dark); }
    .ds-link { border: 0; background: transparent; color: var(--primary-dark); text-decoration: underline; cursor: pointer; }
    :host ::ng-deep .ds-number { width: 7rem; }
    :host ::ng-deep .ds-mode { min-width: 14rem; }
    :host ::ng-deep .ds-product .p-select { width: 100%; }
  `]
})
export class DessertSettingsComponent implements OnInit, OnDestroy {
  config: DessertConfig | null = null;
  products: { id: number; name: string }[] = [];
  newName = '';
  dirty = false;
  saving = false;
  loadFailed = false;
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
    this.load();
    this.productService.getProducts({ limit: 200 } as any).pipe(takeUntil(this.destroy$)).subscribe({
      next: page => { this.products = page.items.map(({ id, name }) => ({ id, name })); this.cdr.markForCheck(); },
      error: () => this.messages.add({ severity: 'warn', summary: 'רשימת המוצרים לא נטענה' }),
    });
  }

  load(): void {
    this.loadFailed = false;
    this.desserts.getConfig().pipe(takeUntil(this.destroy$)).subscribe({
      next: config => {
        const first = !this.config;
        this.config = config;
        this.dirty = false;
        this.newName = '';
        this.cdr.markForCheck();
        // The event screen links to /settings#desserts
        if (first && location.hash === '#desserts') {
          setTimeout(() => document.getElementById('desserts')?.scrollIntoView({ block: 'start' }));
        }
      },
      error: () => { this.loadFailed = !this.config; this.cdr.markForCheck(); },
    });
  }

  add(): void {
    const name = this.newName.trim();
    if (!name || !this.config) return;
    if (this.config.items.some(item => item.name.trim() === name)) {
      this.messages.add({ severity: 'warn', summary: 'הקינוח כבר ברשימה', detail: name });
      return;
    }
    this.config.items.push({ id: null, name, product_id: null, units_per_guest: null, client_price: 0, is_default: true });
    this.newName = '';
    this.dirty = true;
  }

  remove(index: number): void {
    this.config?.items.splice(index, 1);
    this.dirty = true;
  }

  save(): void {
    if (!this.config || this.saving) return;
    this.add(); // a name typed but not yet added is not lost
    if (this.newName.trim()) return;
    if (this.config.items.some(item => !item.name.trim())) {
      this.messages.add({ severity: 'warn', summary: 'יש קינוח בלי שם' });
      return;
    }
    this.saving = true;
    const payload: DessertConfig = {
      ...this.config,
      per_guest: this.config.per_guest ?? 0,
      price: this.config.price ?? 0,
      items: this.config.items.map(item => ({ ...item, client_price: item.client_price ?? 0 })),
    };
    this.desserts.saveConfig(payload).pipe(takeUntil(this.destroy$)).subscribe({
      next: config => {
        this.config = config;
        this.dirty = this.saving = false;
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
