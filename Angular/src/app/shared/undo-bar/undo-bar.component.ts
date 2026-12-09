import { ChangeDetectorRef, Component, Input, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';

interface PendingUndo {
  label: string;
  undo: () => void;
  commit?: () => void;
  timer: ReturnType<typeof setTimeout>;
}

/**
 * "Removed. [Undo]" bar (user 2026-12-09: removals must be reversible). Two uses:
 * - the action already ran: `offer(label, restore)`;
 * - a deferred action: `offer(label, restoreView, commit)` — commit runs when the time is up, the bar is
 *   closed or the page is left, and never after Undo.
 */
@Component({
  selector: 'app-undo-bar',
  standalone: true,
  imports: [CommonModule],
  template: `
    <div class="undo-bar" *ngFor="let item of items" role="status" dir="rtl">
      <i class="pi pi-check-circle"></i>
      <span>{{ item.label }}</span>
      <button type="button" class="undo-btn" (click)="runUndo(item)"><i class="pi pi-undo"></i> ביטול</button>
      <button type="button" class="undo-close" (click)="dismiss(item)" aria-label="סגירה"><i class="pi pi-times"></i></button>
    </div>`,
  styles: [`
    .undo-bar { display: flex; align-items: center; gap: .6rem; padding: .5rem .8rem; margin: .4rem 0;
      border-radius: var(--radius-md); background: var(--surface-hover); border: 1px solid var(--border); }
    .undo-btn { margin-inline-start: auto; border: 0; background: var(--primary-color); color: #fff;
      border-radius: var(--radius-sm); padding: .25rem .7rem; cursor: pointer; font-weight: 600; }
    .undo-close { border: 0; background: transparent; cursor: pointer; color: var(--muted-foreground); }
  `]
})
export class UndoBarComponent implements OnDestroy {
  /** Seconds the undo stays available. */
  @Input() seconds = 10;
  items: PendingUndo[] = [];

  constructor(private readonly cdr: ChangeDetectorRef) {}

  offer(label: string, undo: () => void, commit?: () => void): void {
    const item: PendingUndo = { label, undo, commit, timer: setTimeout(() => this.dismiss(item), this.seconds * 1000) };
    this.items = [...this.items, item];
    this.cdr.markForCheck();
  }

  runUndo(item: PendingUndo): void {
    this.remove(item);
    item.undo();
  }

  /** Time up or closed: a deferred action is carried out. */
  dismiss(item: PendingUndo): void {
    if (!this.items.includes(item)) return;
    this.remove(item);
    item.commit?.();
  }

  private remove(item: PendingUndo): void {
    clearTimeout(item.timer);
    this.items = this.items.filter(row => row !== item);
    this.cdr.markForCheck();
  }

  ngOnDestroy(): void {
    [...this.items].forEach(item => this.dismiss(item));
  }
}
