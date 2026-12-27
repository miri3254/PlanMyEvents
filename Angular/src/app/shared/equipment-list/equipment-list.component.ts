import { Component, EventEmitter, Input, Output } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterLink } from '@angular/router';
import { CalculationRequirement } from '../../core/models/api.models';

/** Where an equipment line came from (CalculationRequirement.source_type). */
export const EQUIPMENT_SOURCES: Record<string, { label: string; order: number }> = {
  table_setting: { label: 'עריכת שולחן לסועד', order: 1 },
  tray_spare: { label: 'חד פעמי ספייר לסועד', order: 1 },
  serving: { label: 'הגשת מנות', order: 2 },
  tablecloths: { label: 'מפות', order: 3 },
  tray_packaging: { label: 'אריזת מגשים', order: 4 },
  event_tool_set: { label: 'סט כלים לאירוע', order: 5 },
  manual_tool: { label: 'תוספות ידניות', order: 6 },
};

interface Contribution { source_type?: string; quantity?: number; formula_label?: string; dish_name?: string; serving_mode?: string }

export interface EquipmentGroup { key: string; label: string; rows: CalculationRequirement[]; cost: number }

export interface WarningLink { text: string; links: { label: string; route: string; query?: Record<string, unknown> }[] }

/** Group tool lines by their main source: the source that contributes most of the quantity. */
export function groupEquipment(rows: CalculationRequirement[]): EquipmentGroup[] {
  const groups = new Map<string, EquipmentGroup>();
  for (const row of rows) {
    const parts = contributions(row);
    const main = parts.reduce<Contribution | null>((best, part) => (!best || (part.quantity ?? 0) > (best.quantity ?? 0) ? part : best), null);
    const key = main?.source_type || row.source_type || 'other';
    const label = EQUIPMENT_SOURCES[key]?.label ?? 'אחר';
    if (!groups.has(key)) groups.set(key, { key, label, rows: [], cost: 0 });
    const group = groups.get(key)!;
    group.rows.push(row);
    group.cost += row.estimated_price || 0;
  }
  return [...groups.values()].sort((a, b) => (EQUIPMENT_SOURCES[a.key]?.order ?? 99) - (EQUIPMENT_SOURCES[b.key]?.order ?? 99));
}

export function contributions(row: CalculationRequirement): Contribution[] {
  const parts = (row.details as { contributions?: Contribution[] } | undefined)?.contributions;
  return parts?.length ? parts : [{ source_type: row.source_type, quantity: row.quantity, formula_label: row.formula_label }];
}

/** A calculation warning with links to the screen that fixes it. */
export function warningLinks(text: string, dishes: { id: number; name: string }[]): WarningLink {
  const links: WarningLink['links'] = [];
  if (text.startsWith('עריכת שולחן:') || text.startsWith('חד פעמי למגשים:')) {
    links.push({ label: 'בחירת הכלים לסועד', route: '/tools', query: { tab: 'table-setting' } });
  }
  if (text.includes('אין כלי הגשה') || text.includes('אין כלים להגשה') || text.includes('חסרים כלים')) {
    const name = text.split(':')[0].trim();
    const dish = dishes.find(d => d.name === name);
    if (dish) links.push({ label: 'פתיחת המנה', route: '/dishes', query: { dish: dish.id, tab: 'serving' } });
    links.push({ label: 'ברירות מחדל לפי סוג מנה', route: '/tools', query: { tab: 'defaults' } });
  }
  return { text, links };
}

/**
 * Event → "רשימת ציוד" (user 2026-12-09): every tool the event takes, grouped by why it is needed
 * (table setting, dish serving, manual additions…), with stock, shortage, packages and cost.
 * A line opens to show where its quantity came from; each warning links to where it is fixed.
 */
@Component({
  selector: 'app-equipment-list',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
  <div class="eq" dir="rtl">
    <div class="eq-warning" *ngFor="let w of warningItems">
      <i class="pi pi-exclamation-triangle"></i>
      <span>{{ w.text }}</span>
      <a *ngFor="let link of w.links" [routerLink]="link.route" [queryParams]="link.query" class="eq-link">{{ link.label }}</a>
    </div>
    <ng-container *ngIf="groups.length">
      <h5 class="eq-title">רשימת ציוד לאירוע
        <span class="eq-total" *ngIf="totalCost">עלות חד פעמי: ₪{{ totalCost | number:'1.0-0' }}</span></h5>
      <div class="eq-group" *ngFor="let group of groups">
        <div class="eq-group-head">
          <strong>{{ group.label }}</strong>
          <span class="eq-muted">{{ group.rows.length }} פריטים</span>
          <span class="eq-muted" *ngIf="group.cost">· ₪{{ group.cost | number:'1.0-0' }}</span>
        </div>
        <table class="calculation-table eq-table">
          <thead><tr><th>כלי</th><th>כמות</th><th>זמין</th><th>חוסר</th><th>אריזות לקנייה</th><th>עלות</th><th></th></tr></thead>
          <tbody>
            <ng-container *ngFor="let row of group.rows">
              <tr [class.eq-short]="row.shortage > 0">
                <td>{{ toolName(row.name) }} <span class="eq-kind">{{ row.is_reusable ? 'אמיתי' : 'חד פעמי' }}</span></td>
                <td><ng-container *ngIf="row.override_key; else plain">
                    <input type="number" min="0" step="1" class="eq-quantity" [value]="row.quantity" [attr.aria-label]="'כמות ' + row.name"
                      (change)="typed.emit({ key: row.override_key!, value: $any($event.target).value })">
                    <button type="button" class="eq-why" *ngIf="row.computed_quantity != null" (click)="typed.emit({ key: row.override_key!, value: null })">לפי החישוב: {{ row.computed_quantity }}</button>
                  </ng-container><ng-template #plain>{{ row.quantity }}</ng-template></td>
                <td>{{ row.available_after_reservations }}</td>
                <td>{{ row.shortage || '—' }}</td>
                <td>{{ row.packages_to_buy ? row.packages_to_buy + ' × ' + row.package_quantity : '—' }}</td>
                <td>{{ row.estimated_price ? '₪' + (row.estimated_price | number:'1.0-2') : '—' }}</td>
                <td><button type="button" class="eq-why" (click)="toggle(row)">{{ open.has(row) ? 'הסתרה' : 'מאיפה?' }}</button></td>
              </tr>
              <tr *ngIf="open.has(row)" class="eq-detail">
                <td colspan="7">
                  <div *ngFor="let part of parts(row)">
                    {{ sourceLabel(part) }}: {{ part.quantity }} · <span class="eq-muted">{{ part.formula_label || '—' }}</span>
                  </div>
                  <div class="eq-muted" *ngIf="row.is_reusable && row.reserved_quantity">משוריין לאירועים אחרים באותו יום: {{ row.reserved_quantity }}</div>
                </td>
              </tr>
            </ng-container>
          </tbody>
        </table>
      </div>
    </ng-container>
  </div>`,
  styles: [`
    .eq-warning { display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; padding: .45rem .7rem; margin: .3rem 0;
      border-radius: var(--radius-sm); background: var(--warning-tint, #fff3cd); }
    .eq-link { font-weight: 600; color: var(--primary); text-decoration: underline; }
    .eq-title { display: flex; gap: .75rem; align-items: baseline; margin: 1rem 0 .4rem; }
    .eq-total { font-weight: 400; color: var(--muted-foreground); font-size: .9rem; }
    .eq-group { margin-bottom: .8rem; }
    .eq-group-head { display: flex; gap: .5rem; align-items: baseline; margin-bottom: .25rem; }
    .eq-muted { color: var(--muted-foreground); font-size: .85rem; }
    .eq-kind { font-size: .75rem; color: var(--muted-foreground); margin-inline-start: .3rem; }
    .eq-why { border: 0; background: transparent; color: var(--primary); cursor: pointer; font-size: .85rem; }
    .eq-table input.eq-quantity { width: 5rem; min-height: 0; padding: .3rem; text-align: center; }
    .eq-short td:nth-child(4) { color: var(--danger-dark); font-weight: 600; }
    .eq-detail td { background: var(--surface-hover); font-size: .85rem; }
    .eq-table { width: 100%; border-collapse: collapse; background: var(--card-bg); }
    .eq-table th, .eq-table td { padding: .5rem .7rem; border: 1px solid var(--border); text-align: right; vertical-align: middle; }
    .eq-table th { background: var(--border); font-weight: 600; white-space: nowrap; }
    .eq-table td:not(:first-child) { white-space: nowrap; }
  `]
})
export class EquipmentListComponent {
  groups: EquipmentGroup[] = [];
  totalCost = 0;
  warningItems: WarningLink[] = [];
  open = new Set<CalculationRequirement>();
  /** A quantity typed for this event; null = back to the calculation. */
  @Output() readonly typed = new EventEmitter<{ key: string; value: string | null }>();

  /** Imported tool names repeat the dishware kind ("כף יפה — חד פעמי"); the kind is shown beside the name. */
  toolName(name: string): string {
    return (name || '').replace(/\s*[—–-]\s*(חד פעמי|אמיתי)\s*$/, '');
  }
  private dishList: { id: number; name: string }[] = [];
  private warningTexts: string[] = [];

  @Input() set rows(value: CalculationRequirement[] | null | undefined) {
    this.groups = groupEquipment(value || []);
    this.totalCost = this.groups.reduce((sum, g) => sum + g.cost, 0);
    this.open.clear();
  }

  @Input() set warnings(value: string[] | null | undefined) {
    this.warningTexts = value || [];
    this.buildWarnings();
  }

  @Input() set dishes(value: { id: number; name: string }[] | null | undefined) {
    this.dishList = value || [];
    this.buildWarnings();
  }

  private buildWarnings(): void {
    this.warningItems = this.warningTexts.map(text => warningLinks(text, this.dishList));
  }

  parts(row: CalculationRequirement) {
    return contributions(row);
  }

  sourceLabel(part: Contribution): string {
    if (part.dish_name) return `${part.dish_name} (${part.serving_mode === 'personal' ? 'אישית' : 'מרכזית'})`;
    return EQUIPMENT_SOURCES[part.source_type || '']?.label ?? 'אחר';
  }

  toggle(row: CalculationRequirement): void {
    if (this.open.has(row)) this.open.delete(row); else this.open.add(row);
  }
}
