import { ChangeDetectorRef, Component, Input, OnDestroy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Subject, forkJoin } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { MessageService } from 'primeng/api';
import { ApiTableSettingService } from '../../services/api-table-setting.service';
import { ApiToolService } from '../../services/api-tool.service';
import { ApiCalculationSettingsService } from '../../services/api-calculation-settings.service';
import { ApiTool, MenuCalculationRow } from '../../core/models/api.models';
import { apiErrorMessage } from '../../core/utils/api-error.util';
import { TableSettingGroup, TableSettingKind } from '../../models/menu.model';
import { inheritedSetting } from './default-setting.util';
import { TableSettingRowsComponent, rowsToSave } from './table-setting-rows.component';

interface GroupView { key: TableSettingGroup; title: string; hint: string; icon: string }

/**
 * Settings / Tools → "עריכת שולחן לסועד" (user 2026-12-27): the tools of every guest, regardless of the
 * dishes. One default set for disposable, one for real dishware, and one of spare disposables for tray
 * menus. More kinds can be added to each group; a menu uses the default until another kind is chosen in it.
 */
@Component({
  selector: 'app-table-settings-editor',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink, ButtonModule, InputTextModule, TableSettingRowsComponent],
  template: `
  <div class="ts" dir="rtl">
    <p class="ts-intro">הכלים של כל סועד, בלי קשר למנות. כל תפריט מקבל לבד את הסט של סוג התפריט שלו. בעריכת התפריט אפשר לבחור או לערוך סט אחר, ובאירוע אפשר לשנות רק לאותו אירוע. כל שינוי נשמר אוטומטית וחל על הטיוטות; אירוע מאושר נשאר עם הסט שאושר בו.</p>
    <p class="ts-intro">הכמות היא מספר כלים, למשל 2 מזלגות "לכל מקום ערוך": באירוע של 100 מקומות יוצאים 200. "לכל שולחן" אומר כלי אחד משותף לכל השולחן, לפי מספר השולחנות באירוע.</p>
    <p *ngIf="loaded && !tools.length" class="ts-note"><i class="pi pi-info-circle"></i>
      עדיין אין כלים במלאי. קודם מוסיפים כלים ב<a routerLink="/tools" [queryParams]="{ tab: 'inventory' }">מלאי הכלים</a>, ואז בוחרים אותם כאן.</p>
    <section class="ts-group" *ngFor="let group of loaded ? groups : []">
      <header class="ts-group-head">
        <div>
          <h4><i [class]="group.icon"></i> {{ group.title }}</h4>
          <p>{{ group.hint }}</p>
        </div>
        <p-button label="סט נוסף" icon="pi pi-plus" size="small" [outlined]="true" (onClick)="addKind(group.key)"></p-button>
      </header>
      <div class="ts-defaults" *ngIf="group.key !== 'tray'">
        <strong>איזה סט יוצא בכל סוג תפריט</strong>
        <label><span>ברירת מחדל</span>
          <select [ngModel]="defaultOf(group.key, null)?.id ?? null" (ngModelChange)="setDefault(group.key, null, $event)"
            [attr.aria-label]="group.title + ', ברירת מחדל'">
            <option *ngFor="let kind of kindsOf(group.key)" [ngValue]="kind.id">{{ kind.name }}</option></select></label>
        <label *ngFor="let row of rows; trackBy: byKey"><span>{{ row.name }}</span>
          <select [ngModel]="defaultOf(group.key, row)?.id ?? null" (ngModelChange)="setDefault(group.key, row, $event)"
            [attr.aria-label]="group.title + ', ' + row.name">
            <option [ngValue]="null">{{ inherited(group.key, row) }}</option>
            <option *ngFor="let kind of kindsOf(group.key)" [ngValue]="kind.id">{{ kind.name }}</option></select></label>
        <small>הרשימה מתעדכנת לבד לפי השורות שבנושא <a routerLink="/settings" fragment="drinks">"שתייה, לחמניות ומפות"</a>. סוג שלא נבחר לו סט מקבל את ברירת המחדל שכתובה אצלו.</small>
      </div>
      <div class="ts-card" *ngFor="let kind of kindsOf(group.key); trackBy: byId">
        <div class="ts-head">
          <input pInputText [(ngModel)]="kind.name" (ngModelChange)="autosave(kind)" class="ts-title" aria-label="שם הסט">
          <span class="ts-chip ts-main" *ngIf="kind.is_default">ברירת מחדל</span>
          <span class="ts-chip ts-main" *ngFor="let row of rowsOf(kind)">{{ row.name }}</span>
          <span class="ts-chip ts-warn" *ngIf="missing(kind)">{{ missing(kind) }} שורות בלי כלי מהמלאי</span>
          <span class="ts-muted" *ngIf="kind.menu_names.length">נבחר בתפריטים: {{ kind.menu_names.join(', ') }}</span>
          <span class="ts-saved" aria-live="polite">
            <ng-container *ngIf="saving === kind"><i class="pi pi-spin pi-spinner"></i> שומר…</ng-container>
            <ng-container *ngIf="saving !== kind && savedKind === kind"><i class="pi pi-check"></i> נשמר</ng-container>
          </span>
        </div>
        <app-table-setting-rows [items]="kind.items" [group]="group.key" [tools]="tools" (changed)="autosave(kind, $event)"></app-table-setting-rows>
        <p class="ts-muted ts-empty" *ngIf="!kind.items.length">עדיין לא נבחרו כלים{{ kind.is_default ? ', ולכן הם לא נספרים באירועים' : '' }}.</p>
        <div class="ts-actions" *ngIf="!kind.is_default">
            <p-button label="לקבוע כברירת מחדל" icon="pi pi-star" size="small" [text]="true" severity="secondary" (onClick)="makeDefault(kind)"></p-button>
            <p-button *ngIf="confirmDelete !== kind" label="מחיקה" icon="pi pi-trash" size="small" [text]="true" severity="danger" (onClick)="confirmDelete = kind"></p-button>
            <span *ngIf="confirmDelete === kind" class="ts-confirm">
              {{ kind.menu_names.length ? 'התפריטים שבחרו בסט הזה יחזרו לברירת המחדל. ' : '' }}למחוק?
              <p-button label="כן, למחוק" size="small" severity="danger" (onClick)="remove(kind)"></p-button>
              <p-button label="ביטול" size="small" [text]="true" (onClick)="confirmDelete = null"></p-button>
            </span>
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
    .ts-defaults { display: grid; grid-template-columns: repeat(auto-fill, minmax(13rem, 1fr)); gap: .6rem 1rem; padding: .7rem .9rem; margin-bottom: .6rem; border-radius: var(--radius-md); background: var(--primary-tint); }
    .ts-defaults strong, .ts-defaults small { grid-column: 1 / -1; }
    .ts-defaults small a { color: var(--primary-text); text-decoration: underline; }
    .ts-defaults label { display: flex; flex-direction: column; gap: .25rem; font-weight: 600; font-size: .9rem; }
    .ts-defaults select { width: 100%; }
    .ts-empty { margin: .6rem 0 0; }
    .ts-actions { display: flex; flex-wrap: wrap; gap: .25rem; align-items: center; margin-top: .35rem; }
    .ts-confirm { display: inline-flex; flex-wrap: wrap; gap: .35rem; align-items: center; font-size: .9rem; color: var(--danger-dark); }
  `]
})
export class TableSettingsEditorComponent implements OnInit, OnDestroy {
  /** The calculation rows of Settings: a menu gets the set of the row it is linked to. */
  rows: MenuCalculationRow[] = [];
  readonly groups: GroupView[] = [
    { key: 'disposable', title: 'עריכת שולחן בחד פעמי', icon: 'pi pi-users',
      hint: 'לאירוע חד פעמי. בשולחן מתוק נספר רק חלק מהסועדים, לפי האחוז בנושא "שולחנות ומלצרים".' },
    { key: 'real', title: 'עריכת שולחן בכלים אמיתיים', icon: 'pi pi-users',
      hint: 'לאירוע עם כלים אמיתיים. אפשר לבחור גם כלי חד פעמי, למשל מפיות.' },
    { key: 'tray', title: 'חד פעמי ספייר לתפריט מגשים', icon: 'pi pi-box',
      hint: 'בתפריט מגשים לא עורכים שולחן ללקוח. הכלים האלה רק עומדים בצד, והכמות היא לפי כל הסועדים באירוע. "לכל שולחן" נספר כאן לפי מספר הסועדים בשולחן שבהגדרות.' },
  ];
  kinds: TableSettingKind[] = [];
  tools: ApiTool[] = [];
  loaded = false;
  saving: TableSettingKind | null = null;
  savedKind: TableSettingKind | null = null;
  confirmDelete: TableSettingKind | null = null;
  private readonly timers = new Map<TableSettingKind, ReturnType<typeof setTimeout>>();
  private savedTimer?: ReturnType<typeof setTimeout>;
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly api: ApiTableSettingService,
    private readonly toolService: ApiToolService,
    private readonly calculations: ApiCalculationSettingsService,
    private readonly messages: MessageService,
    private readonly cdr: ChangeDetectorRef,
  ) {}

  /** Settings keeps a subject that was opened, so rows added in another subject are read when coming back. */
  @Input() set visible(visible: boolean) {
    if (visible && this.loaded) this.calculations.load().pipe(takeUntil(this.destroy$)).subscribe({
      next: ({ config }) => { this.setRows(config.menu_rows); this.cdr.markForCheck(); },
      error: () => this.messages.add({ severity: 'warn', summary: 'סוגי התפריטים לא התעדכנו' }),
    });
  }

  ngOnInit(): void {
    forkJoin({ kinds: this.api.list(), tools: this.toolService.getAllTools(), calculations: this.calculations.load() })
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: ({ kinds, tools, calculations }) => {
          this.kinds = kinds;
          this.setRows(calculations.config.menu_rows);
          this.tools = tools;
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

  // ── which set each calculation row gets ──
  readonly byKey = (_: number, row: MenuCalculationRow) => row.key;

  /** A row that was deleted is no longer anybody's; the server forgot it too. */
  private setRows(rows: MenuCalculationRow[]): void {
    this.rows = rows;
    const known = new Set(['sweet', 'shabbat', ...rows.map(row => row.key)]);
    this.kinds.forEach(kind => kind.default_profiles = kind.default_profiles.filter(key => known.has(key)));
  }

  rowsOf(kind: TableSettingKind): MenuCalculationRow[] {
    return this.rows.filter(row => kind.default_profiles.includes(row.key));
  }

  /** What a row without a choice gets. */
  inherited(group: TableSettingGroup, row: MenuCalculationRow): string {
    if (this.rows.some(other => other.split_to === row.key)) return 'כמו בשבת שלא פוצלה';
    return `ברירת המחדל: ${inheritedSetting(this.kindsOf(group), row)?.name ?? ''}`;
  }

  /** row null = the default of the group. */
  defaultOf(group: TableSettingGroup, row: MenuCalculationRow | null): TableSettingKind | undefined {
    return this.kindsOf(group).find(kind => row ? kind.default_profiles.includes(row.key) : kind.is_default);
  }

  setDefault(group: TableSettingGroup, row: MenuCalculationRow | null, id: number | null): void {
    const present = this.defaultOf(group, row);
    const kind = this.kinds.find(row => row.id === id);
    if (present?.id === id || (!kind && !present)) return;
    if (!row) { this.makeDefault(kind!); return; }
    const target = kind || present!;
    const profiles = kind ? [...kind.default_profiles, row.key] : present!.default_profiles.filter(key => key !== row.key);
    this.api.update(target.id, { default_profiles: profiles }).pipe(takeUntil(this.destroy$)).subscribe({
      next: () => {
        this.kindsOf(group).forEach(set => set.default_profiles = set.default_profiles.filter(key => key !== row.key));
        if (kind) kind.default_profiles = profiles;
        this.messages.add({ severity: 'success', summary: `${row.name}: ${kind?.name || this.inherited(group, row)}` });
        this.cdr.markForCheck();
      },
      error: err => this.failed(err, 'ברירת המחדל לא השתנתה'),
    });
  }

  missing(kind: TableSettingKind): number {
    return kind.items.filter(i => (i.quantity || 0) > 0 && !i.tool_id && i.name).length;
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
    this.api.update(kind.id, { name: kind.name.trim(), items: rowsToSave(kind.items) }).subscribe({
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

  private failed(err: unknown, summary: string): void {
    this.saving = null;
    this.messages.add({ severity: 'error', summary, detail: apiErrorMessage(err, '') });
    this.cdr.markForCheck();
  }

  /** A new kind starts as a copy of the default, so only the differences are left to change. */
  addKind(group: TableSettingGroup): void {
    const existing = this.kindsOf(group);
    let number = existing.length + 1;
    while (existing.some(k => k.name.trim() === `סט ${number}`)) number++;
    const base = existing.find(k => k.is_default);
    this.api.create({ name: `סט ${number}`, group, items: base ? rowsToSave(base.items) : [] }).pipe(takeUntil(this.destroy$)).subscribe({
      next: kind => { this.kinds = [...this.kinds, kind]; this.cdr.markForCheck(); },
      error: err => this.failed(err, 'הסט לא נוסף'),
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
