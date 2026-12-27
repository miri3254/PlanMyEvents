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
import { ApiMenuService } from '../../services/api-menu.service';
import { ApiToolService } from '../../services/api-tool.service';
import { ApiTool } from '../../core/models/api.models';
import { MenuTemplate, TableSettingItem } from '../../models/menu.model';
import { toolOptionsFor } from '../serving-templates/serving-templates.component';

/**
 * Tools hub → "עריכת שולחן לסועד" (user 2026-12-09). The workbook's per-guest tools (plates, glass,
 * napkin, cutlery for every set place), regardless of the dishes. Kept per menu (MenuTemplate.
 * table_setting_items, also editable in the menu form); here every menu is in one place, and the links
 * of one menu can be copied to all the others by row name.
 */
@Component({
  selector: 'app-table-settings-editor',
  standalone: true,
  imports: [CommonModule, FormsModule, ButtonModule, SelectModule, InputTextModule, TooltipModule],
  template: `
  <div class="ts" dir="rtl">
    <p class="ts-intro">
      כלים לכל סועד, בלי קשר למנות: מה שעורכים בכל מקום על השולחן (צלחות, כוס, מפית, סכו״ם).
      הכמות היא לכל מקום ערוך; בשולחן מתוק עורכים לחצי ממספר הסועדים. לכל שורה מקשרים כלי לאירוע חד פעמי וכלי לאירוע עם כלים אמיתיים.
      שורה בלי קישור לא נספרת, ובאירוע תופיע אזהרה. כל שינוי נשמר אוטומטית.
    </p>
    <p *ngIf="!menus.length" class="ts-empty">אין תפריטים רגילים (תפריטי מגשים לא עורכים שולחן).</p>
    <div class="ts-card" *ngFor="let menu of menus">
      <div class="ts-head" (click)="open[menu.id!] = !open[menu.id!]">
        <i class="pi" [class.pi-chevron-down]="open[menu.id!]" [class.pi-chevron-left]="!open[menu.id!]"></i>
        <strong>{{ menu.name }}</strong>
        <span class="ts-chip" [class.ts-warn]="missing(menu)">{{ missing(menu) ? missing(menu) + ' שורות בלי קישור' : 'הכול מקושר' }}</span>
      </div>
      <ng-container *ngIf="open[menu.id!]">
        <table class="ts-table">
          <thead><tr><th>כלי</th><th>כמות</th><th>לפי</th><th>באירוע חד פעמי</th><th>באירוע עם כלים אמיתיים</th><th></th></tr></thead>
          <tbody>
            <tr *ngFor="let item of menu.table_setting_items; let i = index">
              <td><input pInputText [(ngModel)]="item.name" (ngModelChange)="autosave(menu)" aria-label="שם" class="ts-name"></td>
              <td><input type="number" min="0" step="1" [(ngModel)]="item.quantity" (ngModelChange)="autosave(menu)" class="ts-qty" aria-label="כמות"></td>
              <td><select [(ngModel)]="item.quantity_basis" (ngModelChange)="autosave(menu)" aria-label="לפי">
                <option [ngValue]="undefined">לכל מקום ערוך</option><option value="place_setting">לכל מקום ערוך</option>
                <option value="serving_group">לכל 8 מקומות ערוכים</option></select></td>
              <td><p-select [options]="toolOptions('disposable')" optionLabel="label" optionValue="value" [(ngModel)]="item.disposable_tool_id" (ngModelChange)="autosave(menu, true)"
                [filter]="true" filterBy="label" [showClear]="true" placeholder="טרם קושר" appendTo="body" styleClass="ts-tool"></p-select></td>
              <td><p-select [options]="toolOptions('real')" optionLabel="label" optionValue="value" [(ngModel)]="item.real_tool_id" (ngModelChange)="autosave(menu, true)"
                [filter]="true" filterBy="label" [showClear]="true" placeholder="טרם קושר" appendTo="body" styleClass="ts-tool"></p-select></td>
              <td><p-button icon="pi pi-times" [text]="true" severity="danger" size="small" ariaLabel="הסרה" (onClick)="removeRow(menu, i)"></p-button></td>
            </tr>
          </tbody>
        </table>
        <div class="ts-actions">
          <p-button label="הוספת שורה" icon="pi pi-plus" size="small" [text]="true" (onClick)="addRow(menu)"></p-button>
          <span class="ts-saved" aria-live="polite">
            <ng-container *ngIf="saving === menu; else savedState"><i class="pi pi-spin pi-spinner"></i> שומר…</ng-container>
            <ng-template #savedState><ng-container *ngIf="savedMenu === menu"><i class="pi pi-check"></i> נשמר</ng-container></ng-template>
          </span>
          <p-button *ngIf="menus.length > 1" label="העתקת הקישורים לכל התפריטים" icon="pi pi-copy" size="small" [outlined]="true"
            [loading]="copying" (onClick)="copyLinks(menu)"
            pTooltip="בכל תפריט אחר, שורה עם אותו שם תקבל את אותם כלים. שורות אחרות לא משתנות."></p-button>
        </div>
      </ng-container>
    </div>
  </div>`,
  styles: [`
    .ts-intro { color: var(--muted-foreground); margin: 0 0 .75rem; }
    .ts-empty { color: var(--muted-foreground); }
    .ts-card { border: 1px solid var(--border); border-radius: var(--radius-md); padding: .5rem .75rem; margin-bottom: .5rem; background: var(--card-bg); }
    .ts-head { display: flex; gap: .6rem; align-items: center; cursor: pointer; }
    .ts-chip { font-size: .8rem; padding: .1rem .55rem; border-radius: var(--radius-pill); background: var(--surface-hover); }
    .ts-chip.ts-warn { background: var(--warning-tint, #fff3cd); color: var(--warning-dark, #8a6d00); }
    .ts-table { border-collapse: collapse; width: 100%; margin-top: .5rem; }
    .ts-table th, .ts-table td { padding: .3rem .4rem; text-align: start; border-bottom: 1px solid var(--border); }
    .ts-name { min-width: 10rem; }
    .ts-qty { width: 4.5rem; }
    :host ::ng-deep .ts-tool { min-width: 14rem; }
    .ts-saved { font-size: .85rem; color: var(--success-dark, #1f7a3a); align-self: center; }
    .ts-actions { display: flex; gap: .5rem; flex-wrap: wrap; margin-top: .5rem; }
    @media (max-width: 760px) { .ts-card { overflow-x: auto; } .ts-table { min-width: 46rem; } }
  `]
})
export class TableSettingsEditorComponent implements OnInit, OnDestroy {
  menus: MenuTemplate[] = [];
  tools: ApiTool[] = [];
  open: Record<number, boolean> = {};
  saving: MenuTemplate | null = null;
  copying = false;
  savedMenu: MenuTemplate | null = null;
  private readonly timers = new Map<MenuTemplate, ReturnType<typeof setTimeout>>();
  private savedTimer?: ReturnType<typeof setTimeout>;
  private readonly optionCache = new Map<string, { label: string; value: number }[]>();
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly menuService: ApiMenuService,
    private readonly toolService: ApiToolService,
    private readonly messages: MessageService,
    private readonly cdr: ChangeDetectorRef,
  ) {}

  ngOnInit(): void {
    forkJoin({ menus: this.menuService.getMenuTemplates(), tools: this.toolService.getAllTools() })
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: ({ menus, tools }) => {
          this.menus = menus.filter(m => !m.is_tray_menu).map(m => ({ ...m, table_setting_items: (m.table_setting_items || []).map(i => ({ ...i })) }));
          this.tools = tools;
          this.optionCache.clear();
          // Open the menus that still miss links, so the work to do is in sight.
          this.menus.forEach(m => { if (this.missing(m)) this.open[m.id!] = true; });
          this.cdr.markForCheck();
        },
        error: () => this.messages.add({ severity: 'error', summary: 'טעינת עריכת השולחן נכשלה' }),
      });
  }

  ngOnDestroy(): void {
    // Leaving the screen still saves what was typed in the last moment.
    [...this.timers.keys()].forEach(menu => this.flush(menu));
    clearTimeout(this.savedTimer);
    this.destroy$.next();
    this.destroy$.complete();
  }

  toolOptions(kind: 'disposable' | 'real') {
    if (!this.optionCache.has(kind)) this.optionCache.set(kind, toolOptionsFor(this.tools, kind));
    return this.optionCache.get(kind)!;
  }

  /** Rows that a disposable or a real-dishware event would not count. */
  missing(menu: MenuTemplate): number {
    return (menu.table_setting_items || []).filter(i => (i.quantity || 0) > 0 && (!i.disposable_tool_id || !i.real_tool_id)).length;
  }

  /** Every change is saved by itself (user 2026-12-09); typing waits a moment, a picked tool saves at once. */
  autosave(menu: MenuTemplate, now = false): void {
    clearTimeout(this.timers.get(menu));
    this.timers.set(menu, setTimeout(() => this.flush(menu), now ? 0 : 700));
  }

  private flush(menu: MenuTemplate): void {
    if (!this.timers.has(menu)) return;
    clearTimeout(this.timers.get(menu));
    this.timers.delete(menu);
    this.save(menu);
  }

  removeRow(menu: MenuTemplate, index: number): void {
    menu.table_setting_items!.splice(index, 1);
    this.autosave(menu, true);
  }

  addRow(menu: MenuTemplate): void {
    (menu.table_setting_items ||= []).push({ name: '', quantity: 1 } as TableSettingItem);
  }

  private clean(menu: MenuTemplate): TableSettingItem[] {
    return (menu.table_setting_items || []).filter(i => i.name?.trim()).map(i => ({
      name: i.name.trim(), quantity: Number(i.quantity) || 0, quantity_basis: i.quantity_basis || 'place_setting',
      disposable_tool_id: i.disposable_tool_id || null, real_tool_id: i.real_tool_id || null,
    }));
  }

  save(menu: MenuTemplate): void {
    this.saving = menu;
    this.menuService.updateMenuTemplate(menu.id!, { table_setting_items: this.clean(menu) }).subscribe({
      next: () => {
        this.saving = null;
        this.savedMenu = menu;
        clearTimeout(this.savedTimer);
        this.savedTimer = setTimeout(() => { this.savedMenu = null; this.cdr.markForCheck(); }, 2500);
        this.cdr.markForCheck();
      },
      error: err => {
        this.saving = null;
        this.messages.add({ severity: 'error', summary: 'השמירה נכשלה', detail: typeof err?.error?.detail === 'string' ? err.error.detail : '' });
        this.cdr.markForCheck();
      },
    });
  }

  copyLinks(source: MenuTemplate): void {
    const links = new Map(this.clean(source).map(i => [i.name, i]));
    const changed = this.menus.filter(m => m !== source && (m.table_setting_items || []).some(i => links.has(i.name?.trim())));
    if (!changed.length) {
      this.messages.add({ severity: 'info', summary: 'אין בתפריטים האחרים שורות עם אותם שמות' });
      return;
    }
    changed.forEach(m => (m.table_setting_items || []).forEach(i => {
      const link = links.get(i.name?.trim());
      if (link) { i.disposable_tool_id = link.disposable_tool_id; i.real_tool_id = link.real_tool_id; }
    }));
    this.copying = true;
    forkJoin([source, ...changed].map(m => this.menuService.updateMenuTemplate(m.id!, { table_setting_items: this.clean(m) })))
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: () => {
          this.copying = false;
          this.messages.add({ severity: 'success', summary: `הקישורים הועתקו ל-${changed.length} תפריטים ונשמרו` });
          this.cdr.markForCheck();
        },
        error: () => {
          this.copying = false;
          this.messages.add({ severity: 'error', summary: 'ההעתקה נכשלה' });
          this.cdr.markForCheck();
        },
      });
  }
}
