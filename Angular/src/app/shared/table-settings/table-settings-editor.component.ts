import { ChangeDetectorRef, Component, OnDestroy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Subject, forkJoin } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import { ButtonModule } from 'primeng/button';
import { SelectModule } from 'primeng/select';
import { InputTextModule } from 'primeng/inputtext';
import { MessageService } from 'primeng/api';
import { ApiTableSettingService } from '../../services/api-table-setting.service';
import { ApiToolService } from '../../services/api-tool.service';
import { ApiTool } from '../../core/models/api.models';
import { apiErrorMessage } from '../../core/utils/api-error.util';
import { TableSettingGroup, TableSettingItem, TableSettingKind } from '../../models/menu.model';
import { toolOptionsFor } from '../serving-templates/serving-templates.component';

interface GroupView { key: TableSettingGroup; title: string; hint: string; icon: string; perOne: string; perGroup: string }

/**
 * Settings / Tools → "עריכת שולחן לסועד" (user 2026-12-27): the tools of every guest, regardless of the
 * dishes. One default set for disposable, one for real dishware, and one of spare disposables for tray
 * menus. More kinds can be added to each group; a menu uses the default until another kind is chosen in it.
 */
@Component({
  selector: 'app-table-settings-editor',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink, ButtonModule, SelectModule, InputTextModule],
  template: `
  <div class="ts" dir="rtl">
    <p class="ts-intro">הכלים של כל סועד, בלי קשר למנות. כל תפריט מקבל לבד את ברירת המחדל, ובעריכת התפריט אפשר לבחור סוג אחר. כל שינוי נשמר אוטומטית.</p>
    <p *ngIf="loaded && !tools.length" class="ts-note"><i class="pi pi-info-circle"></i>
      עדיין אין כלים במלאי. קודם מוסיפים כלים ב<a routerLink="/tools" [queryParams]="{ tab: 'inventory' }">מלאי הכלים</a>, ואז בוחרים אותם כאן.</p>
    <section class="ts-group" *ngFor="let group of loaded ? groups : []">
      <header class="ts-group-head">
        <div>
          <h4><i [class]="group.icon"></i> {{ group.title }}</h4>
          <p>{{ group.hint }}</p>
        </div>
        <p-button label="סוג נוסף" icon="pi pi-plus" size="small" [outlined]="true" (onClick)="addKind(group.key)"></p-button>
      </header>
      <div class="ts-card" *ngFor="let kind of kindsOf(group.key); trackBy: byId">
        <div class="ts-head">
          <input pInputText [(ngModel)]="kind.name" (ngModelChange)="autosave(kind)" class="ts-title" aria-label="שם הסוג">
          <span class="ts-chip ts-main" *ngIf="kind.is_default">ברירת מחדל</span>
          <span class="ts-chip ts-warn" *ngIf="missing(kind)">{{ missing(kind) }} שורות בלי כלי מהמלאי</span>
          <span class="ts-muted" *ngIf="kind.menu_names.length">נבחר בתפריטים: {{ kind.menu_names.join(', ') }}</span>
          <span class="ts-saved" aria-live="polite">
            <ng-container *ngIf="saving === kind"><i class="pi pi-spin pi-spinner"></i> שומר…</ng-container>
            <ng-container *ngIf="saving !== kind && savedKind === kind"><i class="pi pi-check"></i> נשמר</ng-container>
          </span>
        </div>
        <div class="ts-rows" *ngIf="kind.items.length">
          <div class="ts-row ts-labels" aria-hidden="true"><span>כלי</span><span>כמות</span><span>לפי</span><span></span></div>
          <div class="ts-row" *ngFor="let item of kind.items; let i = index">
            <p-select [options]="toolOptions(group.key)" optionLabel="label" optionValue="value" [ngModel]="item.tool_id" (ngModelChange)="pickTool(kind, item, $event)"
              [filter]="true" filterBy="label" [placeholder]="item.name ? item.name + ' – לבחור כלי' : 'בחירת כלי מהמלאי'" emptyFilterMessage="לא נמצא כלי"
              emptyMessage="אין כלים במלאי" appendTo="body" styleClass="ts-tool" ariaLabel="כלי"></p-select>
            <input pInputText type="number" min="0" step="1" [(ngModel)]="item.quantity" (ngModelChange)="autosave(kind)" class="ts-qty" aria-label="כמות">
            <p-select [options]="basisOptions[group.key]" optionLabel="label" optionValue="value" [(ngModel)]="item.quantity_basis" (ngModelChange)="autosave(kind, true)"
              appendTo="body" styleClass="ts-basis" ariaLabel="לפי"></p-select>
            <p-button icon="pi pi-times" [text]="true" severity="danger" size="small" ariaLabel="הסרת השורה" (onClick)="removeRow(kind, i)"></p-button>
          </div>
        </div>
        <p class="ts-muted ts-empty" *ngIf="!kind.items.length">עדיין לא נבחרו כלים{{ kind.is_default ? ', ולכן הם לא נספרים באירועים' : '' }}.</p>
        <div class="ts-actions">
          <p-button label="הוספת כלי" icon="pi pi-plus" size="small" [text]="true" (onClick)="addRow(kind)"></p-button>
          <ng-container *ngIf="!kind.is_default">
            <p-button label="לקבוע כברירת מחדל" icon="pi pi-star" size="small" [text]="true" severity="secondary" (onClick)="makeDefault(kind)"></p-button>
            <p-button *ngIf="confirmDelete !== kind" label="מחיקה" icon="pi pi-trash" size="small" [text]="true" severity="danger" (onClick)="confirmDelete = kind"></p-button>
            <span *ngIf="confirmDelete === kind" class="ts-confirm">
              {{ kind.menu_names.length ? 'התפריטים שבחרו בסוג הזה יחזרו לברירת המחדל. ' : '' }}למחוק?
              <p-button label="כן, למחוק" size="small" severity="danger" (onClick)="remove(kind)"></p-button>
              <p-button label="ביטול" size="small" [text]="true" (onClick)="confirmDelete = null"></p-button>
            </span>
          </ng-container>
        </div>
      </div>
    </section>
  </div>`,
  styles: [`
    .ts-intro { color: var(--muted-foreground); margin: 0 0 .75rem; }
    .ts-note { background: var(--primary-tint); border-radius: var(--radius-sm); padding: .6rem .8rem; margin: 0 0 1rem; }
    .ts-note a { color: var(--primary-text); text-decoration: underline; }
    .ts-group { margin-bottom: 1.5rem; }
    .ts-group-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; margin-bottom: .5rem; }
    .ts-group-head h4 { margin: 0; font-size: 1.05rem; }
    .ts-group-head h4 i { color: var(--primary); margin-inline-end: .35rem; }
    .ts-group-head p { margin: .15rem 0 0; font-size: .85rem; color: var(--muted-foreground); }
    .ts-group-head p-button { flex: none; }
    .ts-card { border: 1px solid var(--border); border-radius: var(--radius-md); padding: .75rem; margin-bottom: .5rem; background: var(--card-bg); }
    .ts-head { display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; }
    .ts-title { width: 17rem; max-width: 100%; font-weight: 600; }
    .ts-chip { font-size: .8rem; padding: .1rem .55rem; border-radius: var(--radius-pill); background: var(--surface-hover); }
    .ts-chip.ts-main { background: var(--primary-tint); color: var(--primary-text); }
    .ts-chip.ts-warn { background: var(--warning-tint, #fff3cd); color: var(--warning-dark, #8a6d00); }
    .ts-muted { font-size: .85rem; color: var(--muted-foreground); }
    .ts-saved { font-size: .85rem; color: var(--success-dark, #1f7a3a); margin-inline-start: auto; }
    .ts-rows { margin-top: .6rem; }
    .ts-row { display: grid; grid-template-columns: minmax(0, 1fr) 5.5rem 13rem 2.5rem; gap: .5rem; align-items: center; margin-bottom: .4rem; }
    .ts-labels { font-size: .8rem; color: var(--muted-foreground); margin-bottom: .2rem; }
    .ts-qty { width: 100%; }
    :host ::ng-deep .ts-tool, :host ::ng-deep .ts-basis { width: 100%; }
    .ts-empty { margin: .6rem 0 0; }
    .ts-actions { display: flex; flex-wrap: wrap; gap: .25rem; align-items: center; margin-top: .35rem; }
    .ts-confirm { display: inline-flex; flex-wrap: wrap; gap: .35rem; align-items: center; font-size: .9rem; color: var(--danger-dark); }
    @media (max-width: 640px) {
      .ts-labels { display: none; }
      .ts-row { grid-template-columns: 4.5rem minmax(0, 1fr) 2.5rem; padding-bottom: .4rem; border-bottom: 1px solid var(--border); }
      .ts-row > :first-child { grid-column: 1 / -1; }
    }
  `]
})
export class TableSettingsEditorComponent implements OnInit, OnDestroy {
  readonly groups: GroupView[] = [
    { key: 'disposable', title: 'עריכת שולחן בחד פעמי', icon: 'pi pi-users', perOne: 'לכל מקום ערוך', perGroup: 'לכל 8 מקומות ערוכים',
      hint: 'לאירוע חד פעמי. בתפריט של שולחן מתוק עורכים לחצי ממספר הסועדים.' },
    { key: 'real', title: 'עריכת שולחן בכלים אמיתיים', icon: 'pi pi-users', perOne: 'לכל מקום ערוך', perGroup: 'לכל 8 מקומות ערוכים',
      hint: 'לאירוע עם כלים אמיתיים. אפשר לבחור גם כלי חד פעמי, למשל מפיות.' },
    { key: 'tray', title: 'חד פעמי ספייר לתפריט מגשים', icon: 'pi pi-box', perOne: 'לכל סועד', perGroup: 'לכל 8 סועדים',
      hint: 'בתפריט מגשים לא עורכים שולחן ללקוח. הכלים האלה רק עומדים בצד, והכמות היא לפי מספר הסועדים באירוע.' },
  ];
  readonly basisOptions = Object.fromEntries(this.groups.map(g => [g.key, [
    { label: g.perOne, value: 'place_setting' }, { label: g.perGroup, value: 'serving_group' }]])) as Record<TableSettingGroup, { label: string; value: string }[]>;
  kinds: TableSettingKind[] = [];
  tools: ApiTool[] = [];
  loaded = false;
  saving: TableSettingKind | null = null;
  savedKind: TableSettingKind | null = null;
  confirmDelete: TableSettingKind | null = null;
  private readonly timers = new Map<TableSettingKind, ReturnType<typeof setTimeout>>();
  private savedTimer?: ReturnType<typeof setTimeout>;
  private readonly optionCache = new Map<TableSettingGroup, { label: string; value: number }[]>();
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly api: ApiTableSettingService,
    private readonly toolService: ApiToolService,
    private readonly messages: MessageService,
    private readonly cdr: ChangeDetectorRef,
  ) {}

  ngOnInit(): void {
    forkJoin({ kinds: this.api.list(), tools: this.toolService.getAllTools() })
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: ({ kinds, tools }) => {
          this.kinds = kinds;
          this.tools = tools;
          this.optionCache.clear();
          this.loaded = true;
          this.cdr.markForCheck();
        },
        error: () => this.messages.add({ severity: 'error', summary: 'טעינת הכלים לסועד נכשלה' }),
      });
  }

  ngOnDestroy(): void {
    // Leaving the screen still saves what was typed in the last moment.
    [...this.timers.keys()].forEach(kind => this.flush(kind, true));
    clearTimeout(this.savedTimer);
    this.destroy$.next();
    this.destroy$.complete();
  }

  readonly byId = (_: number, kind: TableSettingKind) => kind.id;

  kindsOf(group: TableSettingGroup): TableSettingKind[] {
    return this.kinds.filter(k => k.group === group);
  }

  /** Every tool can be picked (a napkin stays disposable on a real table); the group's own kind comes first. */
  toolOptions(group: TableSettingGroup) {
    if (!this.optionCache.has(group)) {
      const material = group === 'real' ? 'אמיתי' : 'חד פעמי';
      const own = (t: ApiTool) => t.sub_category === material;
      this.optionCache.set(group, toolOptionsFor([...this.tools.filter(own), ...this.tools.filter(t => !own(t))]));
    }
    return this.optionCache.get(group)!;
  }

  missing(kind: TableSettingKind): number {
    return kind.items.filter(i => (i.quantity || 0) > 0 && !i.tool_id && i.name).length;
  }

  pickTool(kind: TableSettingKind, item: TableSettingItem, toolId: number | null): void {
    item.tool_id = toolId;
    item.name = '';  // the row is called like its tool
    this.autosave(kind, true);
  }

  addRow(kind: TableSettingKind): void {
    kind.items.push({ name: '', tool_id: null, quantity: 1, quantity_basis: 'place_setting' });
  }

  removeRow(kind: TableSettingKind, index: number): void {
    kind.items.splice(index, 1);
    this.autosave(kind, true);
  }

  /** Typing waits a moment, a picked value saves at once. */
  autosave(kind: TableSettingKind, now = false): void {
    clearTimeout(this.timers.get(kind));
    this.timers.set(kind, setTimeout(() => this.flush(kind), now ? 0 : 700));
  }

  private flush(kind: TableSettingKind, leaving = false): void {
    if (!this.timers.has(kind)) return;
    if (this.saving && !leaving) { this.autosave(kind); return; }  // one save at a time, so an older one never lands last
    clearTimeout(this.timers.get(kind));
    this.timers.delete(kind);
    if (!kind.name.trim()) return;  // saved once it has a name again
    this.saving = kind;
    this.api.update(kind.id, { name: kind.name.trim(), items: this.rowsToSave(kind) }).subscribe({
      next: () => {
        this.saving = null;
        this.savedKind = kind;
        clearTimeout(this.savedTimer);
        this.savedTimer = setTimeout(() => { this.savedKind = null; this.cdr.markForCheck(); }, 2500);
        this.cdr.markForCheck();
      },
      error: err => this.failed(err, 'השמירה נכשלה'),
    });
  }

  private rowsToSave(kind: TableSettingKind): TableSettingItem[] {
    return kind.items.filter(i => i.tool_id || i.name?.trim()).map(i => ({
      name: i.name?.trim() || '', tool_id: i.tool_id || null, quantity: Math.max(0, Number(i.quantity) || 0),
      quantity_basis: i.quantity_basis || 'place_setting',
    }));
  }

  private failed(err: unknown, summary: string): void {
    this.saving = null;
    this.messages.add({ severity: 'error', summary, detail: apiErrorMessage(err, '') });
    this.cdr.markForCheck();
  }

  /** A new kind starts as a copy of the default, so only the differences are left to change. */
  addKind(group: TableSettingGroup): void {
    const existing = this.kindsOf(group);
    let number = existing.length + 1;
    while (existing.some(k => k.name.trim() === `סוג ${number}`)) number++;
    const base = existing.find(k => k.is_default);
    this.api.create({ name: `סוג ${number}`, group, items: base ? this.rowsToSave(base) : [] }).pipe(takeUntil(this.destroy$)).subscribe({
      next: kind => { this.kinds = [...this.kinds, kind]; this.cdr.markForCheck(); },
      error: err => this.failed(err, 'הסוג לא נוסף'),
    });
  }

  makeDefault(kind: TableSettingKind): void {
    this.api.update(kind.id, { is_default: true }).pipe(takeUntil(this.destroy$)).subscribe({
      next: () => {
        this.kindsOf(kind.group).forEach(k => k.is_default = k === kind);
        this.kinds = [kind, ...this.kinds.filter(k => k !== kind)];
        this.messages.add({ severity: 'success', summary: `"${kind.name}" הוא עכשיו ברירת המחדל` });
        this.cdr.markForCheck();
      },
      error: err => this.failed(err, 'ברירת המחדל לא השתנתה'),
    });
  }

  remove(kind: TableSettingKind): void {
    this.confirmDelete = null;
    clearTimeout(this.timers.get(kind));
    this.timers.delete(kind);
    this.api.remove(kind.id).pipe(takeUntil(this.destroy$)).subscribe({
      next: () => { this.kinds = this.kinds.filter(k => k !== kind); this.cdr.markForCheck(); },
      error: err => this.failed(err, 'המחיקה נכשלה'),
    });
  }
}
