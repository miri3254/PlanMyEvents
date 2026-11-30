import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import { CommonModule } from '@angular/common';
import { TooltipModule } from 'primeng/tooltip';

/**
 * Small icons next to a field label (user 2026-11-30):
 *  warn  = ⚠ something to watch (shown only while it applies)
 *  info  = ⓘ explanation / effect of the field
 *  print = 👁 where the field is printed (documents)
 * Hover shows the text; tap/keyboard focus shows it too (touch screens).
 */
export type FieldHintType = 'warn' | 'info' | 'print';

export interface FieldHint {
  type: FieldHintType;
  text: string;
}

@Component({
  selector: 'app-field-hints',
  standalone: true,
  imports: [CommonModule, TooltipModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <span class="field-hints">
      <i *ngFor="let hint of visibleHints"
         class="field-hint pi"
         [ngClass]="iconClass(hint.type)"
         [pTooltip]="hint.text"
         tooltipPosition="top"
         tooltipEvent="both"
         tabindex="0"
         role="img"
         [attr.aria-label]="hint.text"></i>
    </span>
  `,
  styles: [`
    .field-hints { display: inline-flex; gap: 0.3rem; margin-inline-start: 0.35rem; vertical-align: middle; }
    .field-hint { font-size: 0.85rem; cursor: help; outline: none; }
    .field-hint:focus-visible { box-shadow: 0 0 0 2px var(--p-primary-200, #c7d2fe); border-radius: 50%; }
    .hint-warn { color: var(--p-orange-500, #f97316); }
    .hint-info { color: var(--p-blue-500, #3b82f6); }
    .hint-print { color: var(--p-surface-500, #64748b); }
  `]
})
export class FieldHintsComponent {
  @Input() hints: (FieldHint | null | undefined | false)[] | null = [];

  get visibleHints(): FieldHint[] {
    return (this.hints || []).filter((hint): hint is FieldHint => !!hint && !!hint.text);
  }

  iconClass(type: FieldHintType): string {
    switch (type) {
      case 'warn': return 'pi-exclamation-triangle hint-warn';
      case 'print': return 'pi-eye hint-print';
      default: return 'pi-info-circle hint-info';
    }
  }
}
