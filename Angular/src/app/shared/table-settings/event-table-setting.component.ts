import { Component, EventEmitter, Input, OnChanges, OnInit, Output, SimpleChanges } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { take } from 'rxjs';
import { ButtonModule } from 'primeng/button';
import { SelectModule } from 'primeng/select';
import { ApiTool, EventTableSetting, EventTableSettingView } from '../../core/models/api.models';
import { TableSettingItem, TableSettingKind } from '../../models/menu.model';
import { ApiTableSettingService } from '../../services/api-table-setting.service';
import { TableSettingRowsComponent, rowsToSave, setSummary } from './table-setting-rows.component';

/**
 * Event → "עריכת שולחן" (user 2026-12-28): the event gets the set of its menu; here another set can be
 * chosen, or the tools changed, for this event only. The parent saves.
 */
@Component({
  selector: 'app-event-table-setting',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink, ButtonModule, SelectModule, TableSettingRowsComponent],
  template: `
  <div class="ets" dir="rtl">
    <div class="ets-head">
      <strong>{{ view.group === 'tray' ? 'חד פעמי ספייר' : 'עריכת שולחן לסועד' }}</strong>
      <span class="ets-source">{{ sourceLabel }}</span>
    </div>
    <ng-container *ngIf="!draft; else editing">
      <p class="ets-items">{{ summary || 'לא נבחרו כלים בסט הזה.' }}</p>
      <div class="ets-actions">
        <p-select [options]="options" optionLabel="label" optionValue="value" [ngModel]="chosen" (ngModelChange)="choose($event)"
          [disabled]="busy" appendTo="body" styleClass="ets-select" ariaLabel="הסט של האירוע"></p-select>
        <p-button label="שינוי הכלים רק לאירוע הזה" icon="pi pi-pencil" size="small" [outlined]="true" [disabled]="busy" (onClick)="edit()"></p-button>
        <a routerLink="/tools" [queryParams]="{ tab: 'table-setting' }">כל הסטים במסך הכלים</a>
      </div>
    </ng-container>
    <ng-template #editing>
      <p class="ets-hint">השינוי חל רק על האירוע הזה. הסט של התפריט נשאר כמו שהוא.</p>
      <app-table-setting-rows [items]="draft!" [group]="view.group" [tools]="tools"></app-table-setting-rows>
      <div class="ets-actions">
        <p-button label="שמירה לאירוע הזה" icon="pi pi-check" size="small" [disabled]="busy" (onClick)="saveRows()"></p-button>
        <p-button label="ביטול" size="small" severity="secondary" [text]="true" (onClick)="draft = null"></p-button>
      </div>
    </ng-template>
  </div>`,
  styles: [`
    .ets { display: grid; gap: .5rem; }
    .ets-head, .ets-actions { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem .75rem; }
    .ets-source { padding: .1rem .6rem; border-radius: var(--radius-pill); background: var(--primary-tint); color: var(--primary-text); font-size: .85rem; }
    .ets-items, .ets-hint { margin: 0; }
    .ets-hint { color: var(--muted-foreground); font-size: .9rem; }
    .ets-actions a { color: var(--primary-text); text-decoration: underline; }
    :host ::ng-deep .ets-select { min-width: 14rem; max-width: 100%; }
  `],
})
export class EventTableSettingComponent implements OnInit, OnChanges {
  @Input({ required: true }) view!: EventTableSettingView;
  @Input() tools: ApiTool[] = [];
  @Input() busy = false;
  /** null = back to the menu's set. */
  @Output() readonly choice = new EventEmitter<EventTableSetting | null>();
  draft: TableSettingItem[] | null = null;
  options: { label: string; value: number | null }[] = [];
  chosen: number | null = null;
  summary = '';
  sourceLabel = '';
  private kinds: TableSettingKind[] = [];

  constructor(private readonly api: ApiTableSettingService) {}

  ngOnInit(): void {
    this.api.list().pipe(take(1)).subscribe({ next: kinds => { this.kinds = kinds; this.refresh(); }, error: () => undefined });
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (!changes['view']) return;
    this.draft = null;  // saved, or another event
    this.refresh();
  }

  private refresh(): void {
    const { view } = this;
    this.summary = setSummary(view.items);
    this.sourceLabel = view.edited ? 'שונה באירוע הזה' : view.source === 'event' ? `נבחר באירוע: ${view.name}`
      : `${view.name}, ${{ menu: 'נבחר בתפריט', profile: 'ברירת המחדל לסוג התפריט', default: 'ברירת המחדל' }[view.source]}`;
    this.chosen = view.edited ? -1 : view.source === 'event' ? view.kind_id : null;
    this.options = [
      { label: `לפי התפריט (${view.menu_name})`, value: null },
      ...(view.edited ? [{ label: 'כלים ששונו באירוע הזה', value: -1 }] : []),
      ...this.kinds.filter(kind => kind.group === view.group).map(kind => ({ label: kind.name, value: kind.id as number | null })),
    ];
  }

  choose(value: number | null): void {
    if (value === this.chosen || value === -1) return;
    this.chosen = value;
    this.choice.emit(value ? { group: this.view.group, kind_id: value } : null);
  }

  edit(): void {
    this.draft = this.view.items.map(item => ({ ...item }));
  }

  saveRows(): void {
    this.choice.emit({ group: this.view.group, items: rowsToSave(this.draft!) });
  }
}
