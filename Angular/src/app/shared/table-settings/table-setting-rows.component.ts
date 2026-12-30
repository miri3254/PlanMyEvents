import { ChangeDetectionStrategy, Component, DoCheck, EventEmitter, Input, Output, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { SelectModule } from 'primeng/select';
import { ApiTool, QuantityBasis, ServingMode } from '../../core/models/api.models';
import { TableSettingGroup, TableSettingItem } from '../../models/menu.model';

/** One tool of any list: "2 forks for each guest". */
export interface ToolRow { tool_id?: number | null; name?: string; quantity: number; quantity_basis: QuantityBasis; }

const MODE_BASIS: Record<ServingMode, QuantityBasis> = { personal: 'place_setting', central: 'serving_group' };
/** Kinds of counting that were offered in the past: shown only on a row that has one. */
const OLD_BASES: { label: string; value: QuantityBasis }[] = [
  { label: 'לכל המוזמנים', value: 'guest' }, { label: 'לפי הכמות של המנה', value: 'dish_unit' },
];

/** Tool options for a searchable picker: the tools of this dishware kind (or with no kind set). */
export function toolOptionsFor(tools: ApiTool[], kind?: string | null): { label: string; value: number }[] {
  const material = kind === 'real' ? 'אמיתי' : kind === 'disposable' ? 'חד פעמי' : null;
  return tools
    .filter(t => !material || !t.sub_category || t.sub_category === material)
    .map(t => ({ label: t.sub_category && !t.name.includes(t.sub_category) ? `${t.name} · ${t.sub_category}` : t.name, value: t.id }));
}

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

/**
 * The one way to write "how many, for whom" of tools, everywhere: the set of a guest (Settings, a menu, an event),
 * a serving kit and the own tools of a dish. Every row is filled in already with 1. Edits `items` in place.
 *
 * mode (a kit or a dish): a new row counts by the way of serving, one for each guest or one for each table. It is
 * stored as "auto", so a kit that is used for the other way of serving is counted by that way.
 */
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
        <input pInputText type="number" min="0" step="any" [(ngModel)]="item.quantity" (ngModelChange)="changed.emit(false)" class="ts-qty" aria-label="כמות">
        <p-select [options]="optionsOf(item)" optionLabel="label" optionValue="value" [ngModel]="basisOf(item)" (ngModelChange)="pickBasis(item, $event)"
          appendTo="body" styleClass="ts-basis" ariaLabel="לפי"></p-select>
        <p-button icon="pi pi-times" [text]="true" severity="danger" size="small" ariaLabel="הסרת השורה" (onClick)="remove(i)"></p-button>
      </div>
    </div>
    <p-button label="הוספת כלי" icon="pi pi-plus" size="small" [text]="true" (onClick)="add()"></p-button>`,
  styles: [`
    :host { display: block; }
    .ts-rows { margin-top: .6rem; }
    .ts-row { display: grid; grid-template-columns: minmax(0, 1fr) 4.5rem 9rem 2.5rem; gap: .5rem; align-items: center; margin-bottom: .4rem; }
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
  @Input({ required: true }) items: ToolRow[] = [];
  toolOptions: { label: string; value: number }[] = [];
  basisOptions: { label: string; value: QuantityBasis }[] = [];
  private readonly oldOptions = new Map<QuantityBasis, { label: string; value: QuantityBasis }[]>();
  /** true = a finished choice, false = still typing. */
  @Output() readonly changed = new EventEmitter<boolean>();
  @Output() readonly removed = new EventEmitter<{ item: ToolRow; index: number }>();
  private toolList: ApiTool[] = [];
  private kind: TableSettingGroup = 'disposable';
  private serving?: ServingMode;
  private count = 0;

  constructor(private readonly cdr: ChangeDetectorRef) {}

  @Input() set tools(tools: ApiTool[]) { this.toolList = tools; this.buildOptions(); }
  @Input() set group(group: TableSettingGroup) { this.kind = group; this.buildOptions(); }

  @Input() set mode(mode: ServingMode | undefined) { this.serving = mode; this.buildOptions(); }

  /** A kit offers the tools of its own kind. In a set every tool can be picked (a napkin stays disposable on a real table); the group's own kind comes first. */
  private buildOptions(): void {
    const material = this.kind === 'real' ? 'אמיתי' : 'חד פעמי';
    const own = (tool: ApiTool) => tool.sub_category === material;
    this.toolOptions = this.serving ? toolOptionsFor(this.toolList, this.kind) : toolOptionsFor([...this.toolList.filter(own), ...this.toolList.filter(tool => !own(tool))]);
    this.basisOptions = [{ label: 'לכל סועד', value: 'place_setting' }, { label: 'לכל שולחן', value: 'serving_group' }];
    if (this.serving) this.basisOptions.push({ label: 'לכל האירוע', value: 'event' });
    this.oldOptions.clear();
    OLD_BASES.forEach(old => this.oldOptions.set(old.value, [...this.basisOptions, old]));
  }

  optionsOf(item: ToolRow): { label: string; value: QuantityBasis }[] {
    return this.oldOptions.get(item.quantity_basis) ?? this.basisOptions;
  }

  /** What the row shows: "auto" is written as what it means for this way of serving. */
  basisOf(item: ToolRow): QuantityBasis {
    if (item.quantity_basis === 'auto' && this.serving) return MODE_BASIS[this.serving];
    return item.quantity_basis === 'table' ? 'serving_group' : item.quantity_basis;
  }

  pickBasis(item: ToolRow, basis: QuantityBasis): void {
    item.quantity_basis = this.serving && basis === MODE_BASIS[this.serving] ? 'auto' : basis;
    this.changed.emit(true);
  }

  /** The same array is edited in place, so a row added from outside must also be drawn. */
  ngDoCheck(): void {
    if (this.items.length !== this.count) { this.count = this.items.length; this.cdr.markForCheck(); }
  }

  pickTool(item: ToolRow, toolId: number | null): void {
    item.tool_id = toolId;
    item.name = '';  // the row is called like its tool
    this.changed.emit(true);
  }

  add(): void {
    this.items.push({ name: '', tool_id: null, quantity: 1, quantity_basis: this.serving ? 'auto' : 'place_setting' });
  }

  remove(index: number): void {
    const [item] = this.items.splice(index, 1);
    this.changed.emit(true);
    this.removed.emit({ item, index });
  }
}
