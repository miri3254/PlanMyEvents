import { ChangeDetectorRef, Component, Input, OnDestroy, OnInit, ViewChild } from '@angular/core';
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
import { UndoBarComponent } from '../undo-bar/undo-bar.component';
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
 * Tools hub → "ערכות הגשה" (was Settings → צירופי כלים; user 2026-12-09). A kit lists inventory tools for
 * disposable and/or real dishware; dishes pick a kit per serving mode, and each dish type may have a
 * default kit for personal and for central serving. Quantities are automatic unless "מתקדם" sets a basis.
 * section="templates" shows the kits, section="defaults" the per-type defaults.
 */
@Component({
  selector: 'app-serving-templates',
  standalone: true,
  imports: [CommonModule, FormsModule, ButtonModule, SelectModule, InputTextModule, TooltipModule, UndoBarComponent],
  template: `
  <div class="st" dir="rtl">
  <ng-container *ngIf="section === 'templates'">
    <p class="st-intro">
      ערכת הגשה היא כלי הגשה + סכו״ם שהולכים יחד (למשל "קערה גלאס + כף יפה"), בחד פעמי ובכלים אמיתיים.
      במנה בוחרים ערכה להגשה אישית ו/או מרכזית, ושינוי כאן מתעדכן בכל המנות שמשתמשות בערכה.
      הכמות אוטומטית: הגשה אישית – כלי לכל מקום ערוך; הגשה מרכזית – כלי לכל 8 מקומות ערוכים.
    </p>
    <div class="st-toolbar">
      <input pInputText [(ngModel)]="search" placeholder="חיפוש ערכה לפי שם" class="st-search" />
      <p-button label="ערכה חדשה" icon="pi pi-plus" size="small" (onClick)="addTemplate()"></p-button>
      <p-button label="ייבוא הערכות מהאקסל" icon="pi pi-file-import" size="small" [outlined]="true"
        [loading]="importing" (onClick)="importWorkbook()"
        pTooltip="יוצר את הערכות מגיליונות חישוב כלים באקסל. ערכה שכבר קיימת לא משתנה. כלי שחסר במלאי נוצר בכמות 0."></p-button>
    </div>
    <app-undo-bar #undoBar></app-undo-bar>
    <div class="st-card st-summary" *ngFor="let t of visibleTemplates()" [class.st-open]="expanded[key(t)]">
      <div class="st-row st-head" *ngIf="!expanded[key(t)]">
        <strong>{{ t.name }}</strong>
        <span class="st-chip">{{ t.serving_mode === 'personal' ? 'בדרך כלל אישית' : 'בדרך כלל מרכזית' }}</span>
        <span class="st-used">חד פעמי: {{ toolSummary(t, 'disposable') }} · אמיתי: {{ toolSummary(t, 'real') }}</span>
        <span class="st-used" *ngIf="t.used_by_dishes" [pTooltip]="t.used_by_dish_names?.join(', ')">· {{ t.used_by_dishes }} מנות</span>
        <p-button label="עריכה" icon="pi pi-pencil" size="small" [text]="true" (onClick)="openEdit(t)" styleClass="st-edit"></p-button>
      </div>
      <ng-container *ngIf="expanded[key(t)]">
      <div class="st-row">
        <input pInputText [(ngModel)]="t.name" placeholder="שם הערכה" class="st-name" />
        <p-select [options]="modeOptions" optionLabel="label" optionValue="value" [(ngModel)]="t.serving_mode" appendTo="body"
          pTooltip="לאיזו הגשה הערכה מיועדת בדרך כלל. מנה יכולה לבחור אותה לכל צורת הגשה."></p-select>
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
          <span class="st-warn">{{ deleteWarning(t) }}למחוק?</span>
          <p-button label="כן, למחוק" size="small" severity="danger" (onClick)="deleteTemplate(t)"></p-button>
          <p-button label="ביטול" size="small" [text]="true" (onClick)="confirmDelete = null"></p-button>
        </ng-container>
        <p-button label="ביטול שינויים" size="small" [text]="true" (onClick)="closeEdit(t)"></p-button>
      </div>
      </ng-container>
    </div>
    <p *ngIf="!templates.length" class="st-empty">עדיין אין ערכות. אפשר לייבא את הערכות מהאקסל או להוסיף ערכה חדשה.</p>
  </ng-container>

  <ng-container *ngIf="section === 'defaults'">
    <p class="st-intro">
      מנה שלא נבחרה לה ערכה מקבלת את ערכת ברירת המחדל של הסוג שלה, לפי צורת ההגשה באירוע או בתפריט.
      ערכה שנבחרה במנה עצמה תמיד גוברת. אם לסוג יש רק ערכה לצורה אחת, היא תיספר גם לצורה השנייה ותופיע הערה בחישוב.
    </p>
    <div class="st-toolbar">
      <p-button label="השלמת סוגי מנות וברירות מחדל" icon="pi pi-sparkles" size="small" [outlined]="true"
        [loading]="autofilling" (onClick)="autofill()"
        pTooltip="נותן סוג לכל מנה שעדיין אין לה, לפי הקטגוריות בתפריטים או לפי שם המנה, וקובע ברירות מחדל לסוגים שאין להם. לא משנה מה שכבר נקבע."></p-button>
    </div>
    <div class="st-report" *ngIf="autofillReport">
      {{ autofillReport }}
      <div *ngIf="unknownDishes.length" class="st-unknown">לא זוהה סוג ל-{{ unknownDishes.length }} מנות (אפשר לבחור בטופס המנה): {{ unknownDishes.join(', ') }}</div>
    </div>
    <table class="st-defaults">
      <thead><tr><th>סוג מנה</th><th>הגשה אישית</th><th>הגשה מרכזית</th></tr></thead>
      <tbody>
        <tr *ngFor="let row of defaults">
          <td class="st-type">{{ row.dish_type }}</td>
          <td><p-select [options]="templateOptions('personal')" optionLabel="label" optionValue="value" [(ngModel)]="row.personal_template_id"
            [filter]="true" filterBy="label" [showClear]="true" placeholder="ללא" appendTo="body" styleClass="st-tool"></p-select></td>
          <td><p-select [options]="templateOptions('central')" optionLabel="label" optionValue="value" [(ngModel)]="row.central_template_id"
            [filter]="true" filterBy="label" [showClear]="true" placeholder="ללא" appendTo="body" styleClass="st-tool"></p-select></td>
        </tr>
      </tbody>
    </table>
    <p-button label="שמירת ברירות המחדל" icon="pi pi-save" size="small" severity="success" (onClick)="saveDefaults()"></p-button>
  </ng-container>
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
    .st-empty { color: var(--muted-foreground); }
    .st-report { background: var(--primary-tint); border-radius: var(--radius-sm); padding: .6rem .8rem; margin-bottom: .75rem; }
    .st-unknown { color: var(--muted-foreground); font-size: .85rem; margin-top: .3rem; }
    .st-summary { padding: .4rem .75rem; margin-bottom: .4rem; }
    .st-summary.st-open { padding: .75rem; }
    .st-head { margin: 0; }
    .st-chip { font-size: .8rem; padding: .1rem .55rem; border-radius: var(--radius-pill); background: var(--surface-hover); }
    :host ::ng-deep .st-edit { margin-inline-start: auto; }
    .st-defaults { border-collapse: collapse; margin-bottom: .75rem; }
    .st-defaults th, .st-defaults td { padding: .35rem .5rem; text-align: start; border-bottom: 1px solid var(--border); }
  `]
})
export class ServingTemplatesComponent implements OnInit, OnDestroy {
  @Input() section: 'templates' | 'defaults' = 'templates';
  @ViewChild('undoBar') undoBar?: UndoBarComponent;
  private originals = new Map<ServingTemplate, ServingTemplate>();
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
        error: () => this.messages.add({ severity: 'error', summary: 'טעינת ערכות ההגשה נכשלה' }),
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

  /** Kits for a mode's picker: kits meant for that mode first; any kit may be chosen. */
  templateOptions(mode?: 'personal' | 'central') {
    const saved = this.templates.filter(t => t.id);
    const sorted = mode ? [...saved.filter(t => t.serving_mode === mode), ...saved.filter(t => t.serving_mode !== mode)] : saved;
    return sorted.map(t => ({ label: mode && t.serving_mode !== mode ? `${t.name} (בדרך כלל ${t.serving_mode === 'personal' ? 'אישית' : 'מרכזית'})` : t.name, value: t.id! }));
  }

  openEdit(t: ServingTemplate): void {
    this.originals.set(t, JSON.parse(JSON.stringify(t)));
    this.expanded[this.key(t)] = true;
  }

  /** Close without saving: unsaved edits are thrown away (a new, unsaved kit is removed). */
  closeEdit(t: ServingTemplate): void {
    this.expanded[this.key(t)] = false;
    if (!t.id) {
      this.templates = this.templates.filter(row => row !== t);
      return;
    }
    const original = this.originals.get(t);
    if (original) this.templates[this.templates.indexOf(t)] = original;
    this.originals.delete(t);
  }

  deleteWarning(t: ServingTemplate): string {
    if (!t.used_by_dishes) return '';
    const names = (t.used_by_dish_names || []).slice(0, 6).join(', ');
    return `הערכה תוסר מ-${t.used_by_dishes} מנות (${names}${(t.used_by_dish_names?.length || 0) > 6 ? '…' : ''}), והן יקבלו את ברירת המחדל של הסוג. `;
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
        this.originals.delete(t);
        this.expanded[this.key(saved)] = false;
        this.saving = null;
        this.messages.add({ severity: 'success', summary: 'הערכה נשמרה' });
        this.refresh();
      },
      error: err => {
        this.saving = null;
        this.refresh();
        this.messages.add({ severity: 'error', summary: 'הערכה לא נשמרה', detail: typeof err.error?.detail === 'string' ? err.error.detail : '' });
      },
    });
  }

  /** Deferred delete (user 2026-12-09): the kit disappears at once, and is really deleted only after the
   * undo time passes (or when the page is left). Undo puts it back untouched. */
  deleteTemplate(t: ServingTemplate): void {
    this.confirmDelete = null;
    const index = this.templates.indexOf(t);
    this.templates = this.templates.filter(row => row !== t);
    if (!t.id) return;
    const id = t.id;
    this.undoBar?.offer(`הערכה "${t.name}" נמחקה`, () => {
      this.templates = [...this.templates.slice(0, index), t, ...this.templates.slice(index)];
      this.refresh();
    }, () => {
      // Not takeUntil(destroy$): leaving the page must still complete the delete.
      this.api.remove(id).subscribe({
        error: () => this.messages.add({ severity: 'error', summary: `מחיקת הערכה "${t.name}" נכשלה` }),
      });
    });
    this.refresh();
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
          (stats.templates_created ? ` נוספו ${stats.templates_created} ערכות מהאקסל.` : '');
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
          detail: `נוספו ${stats.templates_created} ערכות${stats.templates_skipped ? `, ${stats.templates_skipped} כבר היו` : ''}${stats.tools_created ? `, נוצרו ${stats.tools_created} כלים חדשים במלאי (כמות 0)` : ''}` });
        this.ngOnInit();
      },
      error: () => { this.importing = false; this.refresh(); this.messages.add({ severity: 'error', summary: 'הייבוא נכשל' }); },
    });
  }
}
