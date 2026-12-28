import { ChangeDetectionStrategy, Component, DoCheck, EventEmitter, Input, Output, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { SelectModule } from 'primeng/select';
import { ApiTool } from '../../core/models/api.models';
import { TableSettingGroup, TableSettingItem } from '../../models/menu.model';
import { toolOptionsFor } from '../serving-templates/serving-templates.component';

/** The rows the server gets: a row without a tool or a name is still being filled in. */
export function rowsToSave(items: TableSettingItem[]): TableSettingItem[] {
  return items.filter(item => item.tool_id || item.name?.trim()).map(item => ({
    name: item.name?.trim() || '', tool_id: item.tool_id || null, quantity: Math.max(0, Number(item.quantity) || 0),
    quantity_basis: item.quantity_basis || 'place_setting',
  }));
}

export function setSummary(items: TableSettingItem[]): string {
  return items.filter(item => item.quantity > 0).map(item => `${item.quantity === 1 ? '' : item.quantity + ' '}${item.name}`).join(' + ');
}

/** The tools of one per-guest set, for editing: in Settings, in a menu and in one event. Edits `items` in place. */
@Component({
  selector: 'app-table-setting-rows',
  standalone: true,
  imports: [CommonModule, FormsModule, ButtonModule, SelectModule, InputTextModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="ts-rows" *ngIf="items.length" dir="rtl">
      <div class="ts-row ts-labels" aria-hidden="true"><span>כלי</span><span>כמות</span><span>לפי</span><span></span></div>
      <div class="ts-row" *ngFor="let item of items; let i = index">
        <p-select [options]="toolOptions" optionLabel="label" optionValue="value" [ngModel]="item.tool_id" (ngModelChange)="pickTool(item, $event)"
          [filter]="true" filterBy="label" [placeholder]="item.name ? item.name + ' – לבחור כלי' : 'בחירת כלי מהמלאי'" emptyFilterMessage="לא נמצא כלי"
          emptyMessage="אין כלים במלאי" appendTo="body" styleClass="ts-tool" ariaLabel="כלי"></p-select>
        <input pInputText type="number" min="0" step="1" [(ngModel)]="item.quantity" (ngModelChange)="changed.emit(false)" class="ts-qty" aria-label="כמות">
        <p-select [options]="basisOptions" optionLabel="label" optionValue="value" [(ngModel)]="item.quantity_basis" (ngModelChange)="changed.emit(true)"
          appendTo="body" styleClass="ts-basis" ariaLabel="לפי"></p-select>
        <p-button icon="pi pi-times" [text]="true" severity="danger" size="small" ariaLabel="הסרת השורה" (onClick)="remove(i)"></p-button>
      </div>
    </div>
    <p-button label="הוספת כלי" icon="pi pi-plus" size="small" [text]="true" (onClick)="add()"></p-button>`,
  styles: [`
    :host { display: block; }
    .ts-rows { margin-top: .6rem; }
    .ts-row { display: grid; grid-template-columns: minmax(0, 1fr) 5.5rem 13rem 2.5rem; gap: .5rem; align-items: center; margin-bottom: .4rem; }
    .ts-labels { font-size: .8rem; color: var(--muted-foreground); margin-bottom: .2rem; }
    .ts-qty { width: 100%; }
    :host ::ng-deep .ts-tool, :host ::ng-deep .ts-basis { width: 100%; }
    @media (max-width: 640px) {
      .ts-labels { display: none; }
      .ts-row { grid-template-columns: 4.5rem minmax(0, 1fr) 2.5rem; padding-bottom: .4rem; border-bottom: 1px solid var(--border); }
      .ts-row > :first-child { grid-column: 1 / -1; }
    }
  `],
})
export class TableSettingRowsComponent implements DoCheck {
  @Input({ required: true }) items: TableSettingItem[] = [];
  toolOptions: { label: string; value: number }[] = [];
  basisOptions: { label: string; value: string }[] = [];
  /** true = a finished choice, false = still typing. */
  @Output() readonly changed = new EventEmitter<boolean>();
  private toolList: ApiTool[] = [];
  private kind: TableSettingGroup = 'disposable';
  private count = 0;

  constructor(private readonly cdr: ChangeDetectorRef) {}

  @Input() set tools(tools: ApiTool[]) { this.toolList = tools; this.buildOptions(); }
  @Input() set group(group: TableSettingGroup) { this.kind = group; this.buildOptions(); }

  /** Every tool can be picked (a napkin stays disposable on a real table); the group's own kind comes first. */
  private buildOptions(): void {
    const material = this.kind === 'real' ? 'אמיתי' : 'חד פעמי';
    const own = (tool: ApiTool) => tool.sub_category === material;
    this.toolOptions = toolOptionsFor([...this.toolList.filter(own), ...this.toolList.filter(tool => !own(tool))]);
    this.basisOptions = [
      { label: this.kind === 'tray' ? 'לכל סועד' : 'לכל מקום ערוך', value: 'place_setting' }, { label: 'לכל שולחן', value: 'serving_group' }];
  }

  /** The same array is edited in place, so a row added from outside must also be drawn. */
  ngDoCheck(): void {
    if (this.items.length !== this.count) { this.count = this.items.length; this.cdr.markForCheck(); }
  }

  pickTool(item: TableSettingItem, toolId: number | null): void {
    item.tool_id = toolId;
    item.name = '';  // the row is called like its tool
    this.changed.emit(true);
  }

  add(): void {
    this.items.push({ name: '', tool_id: null, quantity: 1, quantity_basis: 'place_setting' });
  }

  remove(index: number): void {
    this.items.splice(index, 1);
    this.changed.emit(true);
  }
}
