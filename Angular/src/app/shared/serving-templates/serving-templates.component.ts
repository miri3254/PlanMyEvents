import { ChangeDetectorRef, Component, OnDestroy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Subject, forkJoin } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import { ButtonModule } from 'primeng/button';
import { SelectModule } from 'primeng/select';
import { InputTextModule } from 'primeng/inputtext';
import { TooltipModule } from 'primeng/tooltip';
import { MessageService } from 'primeng/api';
import { ApiServingTemplateService } from '../../services/api-serving-template.service';
import { ApiToolService } from '../../services/api-tool.service';
import { ApiTool, DishTypeDefault, QuantityBasis, ServingTemplate, ServingTemplateItem } from '../../core/models/api.models';

type Kind = 'disposable' | 'real';

export const QUANTITY_BASIS_OPTIONS: { value: QuantityBasis; label: string }[] = [
  { value: 'auto', label: 'אוטומטי לפי צורת ההגשה' },
  { value: 'place_setting', label: 'לכל מקום ערוך' },
  { value: 'serving_group', label: 'כלי לכל 8 מקומות ערוכים' },
  { value: 'event', label: 'לאירוע' },
  { value: 'guest', label: 'לכל סועד' },
  { value: 'dish_unit', label: 'ליחידת מנה' },
];

/** Tool options for a searchable picker: the tools of this dishware kind (or with no kind set). */
export function toolOptionsFor(tools: ApiTool[], kind?: string | null): { label: string; value: number }[] {
  const material = kind === 'real' ? 'אמיתי' : kind === 'disposable' ? 'חד פעמי' : null;
  return tools
    .filter(t => !material || !t.sub_category || t.sub_category === material)
    .map(t => ({ label: t.sub_category && !t.name.includes(t.sub_category) ? `${t.name} · ${t.sub_category}` : t.name, value: t.id }));
}

/**
 * Settings → צירופי כלים (user 2026-12-07). A combination lists inventory tools for disposable
 * and/or real dishware with one serving mode; dishes link to it, and each dish type may have a
 * default. Quantities are automatic by the serving mode unless "מתקדם" sets another basis.
 */
@Component({
  selector: 'app-serving-templates',
  standalone: true,
  imports: [CommonModule, FormsModule, ButtonModule, SelectModule, InputTextModule, TooltipModule],
  template: `
  <div class="st" dir="rtl">
    <p class="st-intro">
      צירוף כלים הוא כלי הגשה + סכו״ם שחוזרים על עצמם (למשל "קערה גלאס + כף יפה"). בוחרים את הכלים מתוך המלאי,
      לחד פעמי ולכלים אמיתיים. במנה בוחרים צירוף במקום להזין כלים, ושינוי כאן מתעדכן בכל המנות שמשתמשות בו.
      הכמות אוטומטית: הגשה אישית – לכל מקום ערוך, הגשה מרכזית – כלי לכל 8 מקומות ערוכים.
    </p>

    <div class="st-toolbar">
      <input pInputText [(ngModel)]="search" placeholder="חיפוש צירוף לפי שם" class="st-search" />
      <p-button label="צירוף חדש" icon="pi pi-plus" size="small" (onClick)="addTemplate()"></p-button>
      <p-button label="ייבוא הצירופים מהאקסל" icon="pi pi-file-import" size="small" [outlined]="true"
        [loading]="importing" (onClick)="importWorkbook()"></p-button>
      <p-button label="השלמת סוגי מנות וברירות מחדל" icon="pi pi-sparkles" size="small" [outlined]="true"
        [loading]="autofilling" (onClick)="autofill()"
        pTooltip="נותן סוג לכל מנה שעדיין אין לה, לפי הקטגוריות בתפריטים או לפי שם המנה, וקובע ברירות מחדל לסוגים שאין להם. לא משנה מה שכבר נקבע."></p-button>
    </div>
    <div class="st-report" *ngIf="autofillReport">
      {{ autofillReport }}
      <div *ngIf="unknownDishes.length" class="st-unknown">לא זוהה סוג ל-{{ unknownDishes.length }} מנות (אפשר לבחור בטופס המנה): {{ unknownDishes.join(', ') }}</div>
    </div>

    <div class="st-card st-summary" *ngFor="let t of visibleTemplates()" [class.st-open]="expanded[key(t)]">
      <div class="st-row st-head" *ngIf="!expanded[key(t)]">
        <strong>{{ t.name }}</strong>
        <span class="st-chip">{{ t.serving_mode === 'personal' ? 'אישית' : 'מרכזית' }}</span>
        <span class="st-used">חד פעמי: {{ toolSummary(t, 'disposable') }} · אמיתי: {{ toolSummary(t, 'real') }}</span>
        <span class="st-used" *ngIf="t.used_by_dishes">· {{ t.used_by_dishes }} מנות</span>
        <p-button label="עריכה" icon="pi pi-pencil" size="small" [text]="true" (onClick)="expanded[key(t)] = true" styleClass="st-edit"></p-button>
      </div>
      <ng-container *ngIf="expanded[key(t)]">
      <div class="st-row">
        <input pInputText [(ngModel)]="t.name" placeholder="שם הצירוף" class="st-name" />
        <p-select [options]="modeOptions" optionLabel="label" optionValue="value" [(ngModel)]="t.serving_mode" appendTo="body"></p-select>
        <span class="st-used" *ngIf="t.used_by_dishes">בשימוש ב-{{ t.used_by_dishes }} מנות</span>
        <span class="st-used" *ngIf="t.dish_types?.length">ברירת מחדל ל: {{ t.dish_types!.join(', ') }}</span>
        <label class="st-adv"><input type="checkbox" [(ngModel)]="advanced[key(t)]"> מתקדם</label>
      </div>
      <div class="st-kinds">
        <div class="st-kind" *ngFor="let kind of kinds">
          <strong>{{ kind === 'real' ? 'כלים אמיתיים' : 'חד פעמי' }}</strong>
          <div class="st-item" *ngFor="let item of itemsOf(t, kind)">
            <p-select [options]="toolOptions(kind)" optionLabel="label" optionValue="value" [(ngModel)]="item.tool_id"
              [filter]="true" filterBy="label" placeholder="בחירת כלי מהמלאי" emptyFilterMessage="לא נמצא כלי" appendTo="body" styleClass="st-tool"></p-select>
            <ng-container *ngIf="advanced[key(t)]">
              <input type="number" min="0" step="0.5" [(ngModel)]="item.quantity" class="st-qty" aria-label="כמות" />
              <p-select [options]="basisOptions" optionLabel="label" optionValue="value" [(ngModel)]="item.quantity_basis" appendTo="body"></p-select>
            </ng-container>
            <p-button icon="pi pi-times" [text]="true" severity="danger" size="small" (onClick)="removeItem(t, item)" ariaLabel="הסרה"></p-button>
          </div>
          <p-button label="הוספת כלי" icon="pi pi-plus" [text]="true" size="small" (onClick)="addItem(t, kind)"></p-button>
        </div>
      </div>
      <div class="st-row st-actions">
        <p-button label="שמירה" icon="pi pi-save" size="small" severity="success" [loading]="saving === t" (onClick)="saveTemplate(t)"></p-button>
        <p-button *ngIf="confirmDelete !== t" label="מחיקה" icon="pi pi-trash" size="small" severity="danger" [text]="true" (onClick)="confirmDelete = t"></p-button>
        <ng-container *ngIf="confirmDelete === t">
          <span class="st-warn">{{ t.used_by_dishes ? 'הצירוף יוסר גם מ-' + t.used_by_dishes + ' מנות. ' : '' }}למחוק?</span>
          <p-button label="כן, למחוק" size="small" severity="danger" (onClick)="deleteTemplate(t)"></p-button>
          <p-button label="ביטול" size="small" [text]="true" (onClick)="confirmDelete = null"></p-button>
        </ng-container>
        <p-button label="סגירה" size="small" [text]="true" (onClick)="expanded[key(t)] = false"></p-button>
      </div>
      </ng-container>
    </div>
    <p *ngIf="!templates.length" class="st-empty">עדיין אין צירופים. אפשר לייבא את הצירופים מהאקסל או להוסיף צירוף חדש.</p>

    <h4 class="st-title">צירוף ברירת מחדל לפי סוג מנה</h4>
    <p class="st-intro">לא חובה. מנה מהסוג הזה שאין לה כלי הגשה משלה תקבל את הצירוף הזה. צירוף שנבחר במנה עצמה תמיד גובר.</p>
    <div class="st-row" *ngFor="let row of defaults">
      <span class="st-type">{{ row.dish_type }}</span>
      <p-select [options]="templateOptions()" optionLabel="label" optionValue="value" [(ngModel)]="row.template_id"
        [filter]="true" filterBy="label" [showClear]="true" placeholder="ללא ברירת מחדל" appendTo="body" styleClass="st-tool"></p-select>
    </div>
    <p-button label="שמירת ברירות המחדל" icon="pi pi-save" size="small" severity="success" (onClick)="saveDefaults()"></p-button>
  </div>`,
  styles: [`
    .st-intro { color: var(--muted-foreground); margin: 0 0 .75rem; }
    .st-toolbar, .st-row { display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; margin-bottom: .5rem; }
    .st-search { min-width: 16rem; }
    .st-card { border: 1px solid var(--border); border-radius: var(--radius-md); padding: .75rem; margin-bottom: .75rem; background: var(--card-bg); }
    .st-name { min-width: 20rem; flex: 1; }
    .st-kinds { display: grid; grid-template-columns: repeat(auto-fit, minmax(18rem, 1fr)); gap: .75rem; }
    .st-item { display: flex; gap: .35rem; align-items: center; margin: .25rem 0; flex-wrap: wrap; }
    :host ::ng-deep .st-tool { min-width: 16rem; }
    .st-qty { width: 5rem; }
    .st-used { font-size: .85rem; color: var(--muted-foreground); }
    .st-adv { font-size: .85rem; margin-inline-start: auto; }
    .st-warn { color: var(--danger-dark); font-size: .9rem; }
    .st-type { min-width: 8rem; font-weight: 600; }
    .st-title { margin: 1.25rem 0 .25rem; }
    .st-empty { color: var(--muted-foreground); }
    .st-report { background: var(--primary-tint); border-radius: var(--radius-sm); padding: .6rem .8rem; margin-bottom: .75rem; }
    .st-unknown { color: var(--muted-foreground); font-size: .85rem; margin-top: .3rem; }
    .st-summary { padding: .4rem .75rem; margin-bottom: .4rem; }
    .st-summary.st-open { padding: .75rem; }
    .st-head { margin: 0; }
    .st-chip { font-size: .8rem; padding: .1rem .55rem; border-radius: var(--radius-pill); background: var(--surface-hover); }
    :host ::ng-deep .st-edit { margin-inline-start: auto; }
  `]
})
export class ServingTemplatesComponent implements OnInit, OnDestroy {
  templates: ServingTemplate[] = [];
  defaults: DishTypeDefault[] = [];
  tools: ApiTool[] = [];
  search = '';
  advanced: Record<string, boolean> = {};
  expanded: Record<string, boolean> = {};
  saving: ServingTemplate | null = null;
  confirmDelete: ServingTemplate | null = null;
  importing = false;
  autofilling = false;
  autofillReport = '';
  unknownDishes: string[] = [];
  readonly kinds: Kind[] = ['disposable', 'real'];
  readonly basisOptions = QUANTITY_BASIS_OPTIONS;
  readonly modeOptions = [{ value: 'central', label: 'הגשה מרכזית' }, { value: 'personal', label: 'הגשה אישית' }];
  private readonly toolOptionCache = new Map<string, { label: string; value: number }[]>();
  private newKeys = new WeakMap<ServingTemplate, string>();
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly api: ApiServingTemplateService,
    private readonly toolService: ApiToolService,
    private readonly messages: MessageService,
    private readonly cdr: ChangeDetectorRef,
  ) {}

  /** The Settings page is OnPush: async results must mark this view (and its parents) for check. */
  private refresh(): void {
    this.cdr.markForCheck();
  }

  ngOnInit(): void {
    forkJoin({ templates: this.api.list(), defaults: this.api.dishTypeDefaults(), tools: this.toolService.getAllTools() })
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: ({ templates, defaults, tools }) => {
          this.templates = templates;
          this.defaults = defaults;
          this.tools = tools;
          this.toolOptionCache.clear();
          this.refresh();
        },
        error: () => this.messages.add({ severity: 'error', summary: 'טעינת צירופי הכלים נכשלה' }),
      });
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  key(t: ServingTemplate): string {
    if (t.id) return String(t.id);
    if (!this.newKeys.has(t)) this.newKeys.set(t, 'new-' + Math.random().toString(36).slice(2));
    return this.newKeys.get(t)!;
  }

  visibleTemplates(): ServingTemplate[] {
    const term = this.search.trim();
    return term ? this.templates.filter(t => !t.id || t.name.includes(term)) : this.templates;
  }

  toolOptions(kind: Kind) {
    if (!this.toolOptionCache.has(kind)) this.toolOptionCache.set(kind, toolOptionsFor(this.tools, kind));
    return this.toolOptionCache.get(kind)!;
  }

  templateOptions() {
    return this.templates.filter(t => t.id).map(t => ({ label: t.name, value: t.id! }));
  }

  toolSummary(t: ServingTemplate, kind: Kind): string {
    const names = this.itemsOf(t, kind).map(i => i.tool_name || this.tools.find(tool => tool.id === i.tool_id)?.name).filter(Boolean)
      .map(name => name!.replace(/ — (חד פעמי|אמיתי)$/, ''));
    return names.length ? names.join(' + ') : '—';
  }

  itemsOf(t: ServingTemplate, kind: Kind): ServingTemplateItem[] {
    return t.items.filter(i => i.dishware_type === kind);
  }

  addTemplate(): void {
    const t: ServingTemplate = { name: '', serving_mode: 'central', items: [] };
    this.addItem(t, 'disposable');
    this.addItem(t, 'real');
    this.templates = [t, ...this.templates];
    this.expanded[this.key(t)] = true;
    this.search = '';
  }

  addItem(t: ServingTemplate, kind: Kind): void {
    t.items.push({ tool_id: null, dishware_type: kind, quantity: 1, quantity_basis: 'auto' });
  }

  removeItem(t: ServingTemplate, item: ServingTemplateItem): void {
    t.items.splice(t.items.indexOf(item), 1);
  }

  saveTemplate(t: ServingTemplate): void {
    const items = t.items.filter(i => i.tool_id);
    if (!t.name.trim() || !items.length) {
      this.messages.add({ severity: 'warn', summary: 'יש להזין שם ולבחור לפחות כלי אחד מהמלאי' });
      return;
    }
    this.saving = t;
    this.api.save({ ...t, items }).pipe(takeUntil(this.destroy$)).subscribe({
      next: saved => {
        this.templates[this.templates.indexOf(t)] = saved;
        this.saving = null;
        this.messages.add({ severity: 'success', summary: 'צירוף הכלים נשמר' });
        this.refresh();
      },
      error: err => {
        this.saving = null;
        this.refresh();
        this.messages.add({ severity: 'error', summary: 'הצירוף לא נשמר', detail: typeof err.error?.detail === 'string' ? err.error.detail : '' });
      },
    });
  }

  deleteTemplate(t: ServingTemplate): void {
    this.confirmDelete = null;
    if (!t.id) {
      this.templates = this.templates.filter(row => row !== t);
      return;
    }
    this.api.remove(t.id).pipe(takeUntil(this.destroy$)).subscribe({
      next: () => {
        this.templates = this.templates.filter(row => row !== t);
        this.defaults.forEach(row => { if (row.template_id === t.id) row.template_id = null; });
        this.messages.add({ severity: 'success', summary: 'צירוף הכלים נמחק' });
        this.refresh();
      },
      error: () => this.messages.add({ severity: 'error', summary: 'המחיקה נכשלה' }),
    });
  }

  saveDefaults(): void {
    this.api.saveDishTypeDefaults(this.defaults).pipe(takeUntil(this.destroy$)).subscribe({
      next: rows => {
        this.defaults = rows;
        this.messages.add({ severity: 'success', summary: 'ברירות המחדל לפי סוג מנה נשמרו' });
        this.api.list().pipe(takeUntil(this.destroy$)).subscribe(list => { this.templates = list; this.refresh(); });
      },
      error: () => this.messages.add({ severity: 'error', summary: 'ברירות המחדל לא נשמרו' }),
    });
  }

  autofill(): void {
    this.autofilling = true;
    this.api.autofill().pipe(takeUntil(this.destroy$)).subscribe({
      next: stats => {
        this.autofilling = false;
        this.unknownDishes = stats.unknown;
        this.autofillReport = `סוג נקבע ל-${stats.by_menu + stats.by_name} מנות (${stats.by_menu} לפי התפריטים, ${stats.by_name} לפי השם); ` +
          `${stats.already_set} כבר היו עם סוג. ברירות מחדל חדשות: ${stats.defaults_set.length ? stats.defaults_set.join(', ') : 'אין'}.` +
          (stats.templates_created ? ` נוספו ${stats.templates_created} צירופים מהאקסל.` : '');
        this.ngOnInit();
      },
      error: () => { this.autofilling = false; this.refresh(); this.messages.add({ severity: 'error', summary: 'ההשלמה נכשלה' }); },
    });
  }

  importWorkbook(): void {
    this.importing = true;
    this.api.importWorkbook().pipe(takeUntil(this.destroy$)).subscribe({
      next: stats => {
        this.importing = false;
        this.messages.add({ severity: 'success', summary: 'הייבוא הסתיים',
          detail: `נוספו ${stats.templates_created} צירופים${stats.templates_skipped ? `, ${stats.templates_skipped} כבר היו` : ''}${stats.tools_created ? `, נוצרו ${stats.tools_created} כלים חדשים במלאי (כמות 0)` : ''}` });
        this.ngOnInit();
      },
      error: () => { this.importing = false; this.refresh(); this.messages.add({ severity: 'error', summary: 'הייבוא נכשל' }); },
    });
  }
}
