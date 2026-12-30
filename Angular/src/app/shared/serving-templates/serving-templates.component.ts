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
import { TableSettingRowsComponent } from '../table-settings/table-setting-rows.component';
import { ApiTool, DishTypeDefault, ServingTemplate, ServingTemplateItem } from '../../core/models/api.models';

type Kind = 'disposable' | 'real';

/**
 * Tools hub → "ערכות הגשה" (was Settings → צירופי כלים; user 2026-12-09). A kit lists inventory tools for
 * disposable and/or real dishware; dishes pick a kit per serving mode, and each dish type may have a
 * default kit for personal and for central serving. Every tool shows its quantity: 1 for each guest or table.
 * section="templates" shows the kits, section="defaults" the per-type defaults.
 */
@Component({
  selector: 'app-serving-templates',
  standalone: true,
  imports: [CommonModule, FormsModule, ButtonModule, SelectModule, InputTextModule, TooltipModule, UndoBarComponent, TableSettingRowsComponent],
  template: `
  <div class="st" dir="rtl">
  <ng-container *ngIf="section === 'templates'">
    <p class="st-intro">
      ערכת הגשה היא כלי הגשה + סכו״ם שהולכים יחד (למשל "קערה גלאס + כף יפה"), בחד פעמי ובכלים אמיתיים.
      את הערכה בוחרים בכרטיס המנה. הכמות כבר מלאה: בהגשה אישית 1 לכל סועד, ובהגשה מרכזית 1 לכל שולחן. משנים אותה רק כשצריך, למשל 2 כפות הגשה לכל שולחן.
    </p>
    <div class="st-toolbar">
      <input pInputText [(ngModel)]="search" placeholder="חיפוש ערכה לפי שם" class="st-search" />
      <p-button label="ערכה חדשה" icon="pi pi-plus" size="small" (onClick)="addTemplate()"></p-button>
      <span class="st-saved" *ngIf="savedNote" aria-live="polite"><i class="pi pi-check"></i> {{ savedNote }}</span>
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
        <input pInputText [(ngModel)]="t.name" (ngModelChange)="autosave(t)" placeholder="שם הערכה" class="st-name" />
        <p-select [options]="modeOptions" optionLabel="label" optionValue="value" [(ngModel)]="t.serving_mode" (ngModelChange)="autosave(t)" appendTo="body"
          pTooltip="לאיזו הגשה הערכה מיועדת בדרך כלל. מנה יכולה לבחור אותה לכל צורת הגשה."></p-select>
        <span class="st-used" *ngIf="t.used_by_dishes">בשימוש ב-{{ t.used_by_dishes }} מנות</span>
        <span class="st-used" *ngIf="t.dish_types?.length">ברירת מחדל ל: {{ t.dish_types!.join(', ') }}</span>
        <span class="st-used">כל שינוי נשמר אוטומטית</span>
      </div>
      <div class="st-kinds">
        <div class="st-kind" *ngFor="let kind of kinds">
          <strong>{{ kind === 'real' ? 'כלים אמיתיים' : 'חד פעמי' }}</strong>
          <app-table-setting-rows [items]="itemsOf(t, kind)" [group]="kind" [mode]="t.serving_mode" [tools]="tools" (changed)="rowsChanged(t)"></app-table-setting-rows>
        </div>
      </div>
      <div class="st-row st-actions">
        <p-button label="סגירה" icon="pi pi-check" size="small" [outlined]="true" (onClick)="closeEdit(t)"></p-button>
        <p-button *ngIf="confirmDelete !== t" label="מחיקה" icon="pi pi-trash" size="small" severity="danger" [text]="true" (onClick)="confirmDelete = t"></p-button>
        <ng-container *ngIf="confirmDelete === t">
          <span class="st-warn">{{ deleteWarning(t) }}למחוק?</span>
          <p-button label="כן, למחוק" size="small" severity="danger" (onClick)="deleteTemplate(t)"></p-button>
          <p-button label="ביטול" size="small" [text]="true" (onClick)="confirmDelete = null"></p-button>
        </ng-container>
        <p-button label="ביטול השינויים שעשיתי עכשיו" size="small" [text]="true" (onClick)="revertEdit(t)"></p-button>
      </div>
      </ng-container>
    </div>
    <p *ngIf="!templates.length" class="st-empty">עדיין אין ערכות. אפשר להוסיף ערכה חדשה.</p>
  </ng-container>

  <ng-container *ngIf="section === 'defaults'">
    <p class="st-intro">
      הכלים שיוצאים עם כל סוג מנה, אם לא נבחרו כלים אחרים בכרטיס המנה עצמה.
    </p>
    <table class="st-defaults">
      <thead><tr><th>סוג מנה</th><th>הגשה אישית</th><th>הגשה מרכזית</th></tr></thead>
      <tbody>
        <tr *ngFor="let row of defaults">
          <td class="st-type">{{ row.dish_type }}</td>
          <td data-label="הגשה אישית"><p-select [options]="templateOptions('personal')" optionLabel="label" optionValue="value" [(ngModel)]="row.personal_template_id" (ngModelChange)="saveDefaults()"
            [filter]="true" filterBy="label" [showClear]="true" placeholder="ללא" appendTo="body" styleClass="st-tool"></p-select></td>
          <td data-label="הגשה מרכזית"><p-select [options]="templateOptions('central')" optionLabel="label" optionValue="value" [(ngModel)]="row.central_template_id" (ngModelChange)="saveDefaults()"
            [filter]="true" filterBy="label" [showClear]="true" placeholder="ללא" appendTo="body" styleClass="st-tool"></p-select></td>
        </tr>
      </tbody>
    </table>
    <p class="st-used">כל בחירה נשמרת אוטומטית. <span class="st-saved" *ngIf="savedNote" aria-live="polite"><i class="pi pi-check"></i> {{ savedNote }}</span></p>
  </ng-container>
  </div>`,
  styles: [`
    .st-intro { color: var(--muted-foreground); margin: 0 0 .75rem; }
    .st-toolbar, .st-row { display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; margin-bottom: .5rem; }
    .st-search { min-width: 16rem; }
    .st-card { border: 1px solid var(--border); border-radius: var(--radius-md); padding: .75rem; margin-bottom: .75rem; background: var(--card-bg); }
    .st-name { min-width: 20rem; flex: 1; }
    .st-kinds { display: grid; grid-template-columns: repeat(auto-fit, minmax(26rem, 1fr)); gap: .75rem; }
    :host ::ng-deep .st-tool { min-width: 16rem; }
    .st-used { font-size: .85rem; color: var(--muted-foreground); }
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
    .st-saved { font-size: .85rem; color: var(--success-dark, #1f7a3a); }
    .st-defaults { border-collapse: collapse; margin-bottom: .75rem; }
    .st-defaults th, .st-defaults td { padding: .35rem .5rem; text-align: start; border-bottom: 1px solid var(--border); }
    @media (max-width: 640px) {
      .st-search, .st-name { min-width: 0; flex: 1 1 100%; width: 100%; }
      .st-kinds { grid-template-columns: minmax(0, 1fr); }
      :host ::ng-deep .st-tool { min-width: 0; flex: 1; }
      .st-defaults, .st-defaults tbody { display: block; }
      .st-defaults thead { display: none; }
      .st-defaults tr { display: grid; grid-template-columns: 1fr 1fr; gap: .35rem .5rem; padding: .6rem 0; border-bottom: 1px solid var(--border); }
      .st-defaults td { display: block; min-width: 0; padding: 0; border: 0; }
      .st-defaults .st-type { grid-column: 1 / -1; }
      .st-defaults td[data-label]::before { content: attr(data-label); display: block; font-size: .8rem; color: var(--muted-foreground); }
      :host ::ng-deep .st-defaults .st-tool { min-width: 0; width: 100%; }
    }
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
  expanded: Record<string, boolean> = {};
  saving: ServingTemplate | null = null;
  confirmDelete: ServingTemplate | null = null;
  savedNote = '';
  private savedTimer?: ReturnType<typeof setTimeout>;
  private readonly autosaveTimers = new Map<ServingTemplate, ReturnType<typeof setTimeout>>();
  readonly kinds: Kind[] = ['disposable', 'real'];
  readonly modeOptions = [{ value: 'central', label: 'הגשה מרכזית' }, { value: 'personal', label: 'הגשה אישית' }];
  /** The rows of each dishware kind, edited in place; the kit gets them back on every change. */
  private rows = new WeakMap<ServingTemplate, Record<Kind, ServingTemplateItem[]>>();
  private newKeys = new WeakMap<ServingTemplate, string>();
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly api: ApiServingTemplateService,
    private readonly toolService: ApiToolService,
    private readonly messages: MessageService,
    private readonly cdr: ChangeDetectorRef,
  ) {}

  /** A parent may be OnPush: async results must mark this view (and its parents) for check. */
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
          this.refresh();
        },
        error: () => this.messages.add({ severity: 'error', summary: 'טעינת ערכות ההגשה נכשלה' }),
      });
  }

  ngOnDestroy(): void {
    // Moving to another tab or page still saves what was typed in the last moment.
    this.autosaveTimers.forEach((timer, t) => {
      clearTimeout(timer);
      if (this.isValid(t) && (t.id || this.saving !== t)) this.api.save(this.toSave(t)).subscribe({
        error: () => this.messages.add({ severity: 'error', summary: 'הערכה לא נשמרה' }) });
    });
    clearTimeout(this.savedTimer);
    this.destroy$.next();
    this.destroy$.complete();
  }

  /** A short "saved" note instead of a toast for every change (user 2026-12-09: saving is automatic everywhere). */
  private noteSaved(text = 'נשמר'): void {
    this.savedNote = text;
    clearTimeout(this.savedTimer);
    this.savedTimer = setTimeout(() => { this.savedNote = ''; this.refresh(); }, 2500);
    this.refresh();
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

  /** Close the editor: changes are already saved (a new kit with no name or no tool yet is dropped). */
  closeEdit(t: ServingTemplate): void {
    this.flush(t);
    this.expanded[this.key(t)] = false;
    this.originals.delete(t);
    if (!t.id && !this.isValid(t)) this.templates = this.templates.filter(row => row !== t);
  }

  /** Put the kit back as it was when the editor opened, and save that. */
  revertEdit(t: ServingTemplate): void {
    clearTimeout(this.autosaveTimers.get(t));
    this.autosaveTimers.delete(t);
    this.expanded[this.key(t)] = false;
    const original = this.originals.get(t);
    this.originals.delete(t);
    if (!t.id) { this.templates = this.templates.filter(row => row !== t); return; }
    if (!original) return;
    Object.assign(t, original);
    this.rows.delete(t);
    this.saveTemplate(t);
  }

  deleteWarning(t: ServingTemplate): string {
    if (!t.used_by_dishes) return '';
    const names = (t.used_by_dish_names || []).slice(0, 6).join(', ');
    return `הערכה תוסר מ-${t.used_by_dishes} מנות (${names}${(t.used_by_dish_names?.length || 0) > 6 ? '…' : ''}), והן יקבלו את ברירת המחדל של הסוג. `;
  }

  toolSummary(t: ServingTemplate, kind: Kind): string {
    const names = this.itemsOf(t, kind).filter(i => i.quantity > 0).map(i => ({ quantity: i.quantity, name: i.tool_name || this.tools.find(tool => tool.id === i.tool_id)?.name }))
      .filter(i => i.name).map(i => (i.quantity === 1 ? '' : i.quantity + ' ') + i.name!.replace(/ — (חד פעמי|אמיתי)$/, ''));
    return names.length ? names.join(' + ') : '—';
  }

  itemsOf(t: ServingTemplate, kind: Kind): ServingTemplateItem[] {
    if (!this.rows.has(t)) {
      this.rows.set(t, { disposable: t.items.filter(i => i.dishware_type === 'disposable'), real: t.items.filter(i => i.dishware_type === 'real') });
    }
    return this.rows.get(t)![kind];
  }

  /** The rows of the two kinds are the kit's tools. */
  rowsChanged(t: ServingTemplate): void {
    t.items = this.kinds.flatMap(kind => this.itemsOf(t, kind).map(item => Object.assign(item, {
      dishware_type: kind, tool_name: this.tools.find(tool => tool.id === item.tool_id)?.name ?? null })));
    this.autosave(t);
  }

  addTemplate(): void {
    const t: ServingTemplate = { name: '', serving_mode: 'central',
      items: this.kinds.map(kind => ({ tool_id: null, dishware_type: kind, quantity: 1, quantity_basis: 'auto' })) };
    this.templates = [t, ...this.templates];
    this.expanded[this.key(t)] = true;
    this.search = '';
  }

  private isValid(t: ServingTemplate): boolean {
    return !!t.name?.trim() && t.items.some(i => i.tool_id);
  }

  /** Every change is saved by itself, shortly after typing stops; a kit is saved once it has a name and a tool. */
  autosave(t: ServingTemplate): void {
    clearTimeout(this.autosaveTimers.get(t));
    this.autosaveTimers.set(t, setTimeout(() => this.flush(t), 700));
  }

  private flush(t: ServingTemplate): void {
    if (!this.autosaveTimers.has(t)) return;
    if (this.saving === t) { this.autosave(t); return; }  // a save is on its way: try again after it
    clearTimeout(this.autosaveTimers.get(t));
    this.autosaveTimers.delete(t);
    if (this.isValid(t)) this.saveTemplate(t);
  }

  private toSave(t: ServingTemplate): ServingTemplate {
    return { ...t, items: t.items.filter(i => i.tool_id).map(i => ({
      tool_id: i.tool_id, dishware_type: i.dishware_type, quantity: i.quantity ?? 1, quantity_basis: i.quantity_basis })) };
  }

  saveTemplate(t: ServingTemplate): void {
    if (!this.isValid(t)) return;
    this.saving = t;
    this.api.save(this.toSave(t)).pipe(takeUntil(this.destroy$)).subscribe({
      next: saved => {
        // Keep the object being edited (its inputs stay bound); take the server's id and usage.
        const key = this.key(t);
        t.id = saved.id;
        t.used_by_dishes = saved.used_by_dishes;
        t.used_by_dish_names = saved.used_by_dish_names;
        t.dish_types = saved.dish_types;
        if (this.expanded[key]) this.expanded[this.key(t)] = true;
        this.saving = null;
        this.noteSaved(`"${t.name}" נשמרה`);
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
        this.noteSaved('ברירות המחדל נשמרו');
        this.api.list().pipe(takeUntil(this.destroy$)).subscribe(list => { this.templates = list; this.refresh(); });
      },
      error: () => this.messages.add({ severity: 'error', summary: 'ברירות המחדל לא נשמרו' }),
    });
  }

}
