import { ChangeDetectionStrategy, ChangeDetectorRef, Component, EventEmitter, Input, Output, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Observable } from 'rxjs';
import { finalize } from 'rxjs/operators';
import { ButtonModule } from 'primeng/button';
import { DialogModule } from 'primeng/dialog';
import { InputTextModule } from 'primeng/inputtext';
import { ApiDeleteAllService, DeleteAllKind, DeleteAllPreview, DeleteAllResult } from '../../services/api-delete-all.service';
import { apiErrorMessage } from '../../core/utils/api-error.util';

/** What the person has to type before the whole system is emptied. */
const CONFIRM_WORD = 'מחיקה';

/** Said before deleting, when emptying the table also changes something else. */
const NOTES: Partial<Record<DeleteAllKind, string>> = {
  dishes: 'המנות יוסרו גם מהתפריטים.',
  serving_templates: 'מנות שמקושרות לערכה יישארו בלי ערכה, עד שבוחרים להן אחרת.',
  table_settings: 'סטים שהם ברירת מחדל יישארו ריקים, ותפריטים שנבחר להם סט אחר יחזרו לברירת המחדל.',
};
/** What to delete first, so that nothing has to stay. */
const FIRST: Partial<Record<DeleteAllKind, string>> = {
  products: 'את האירועים ואת המנות',
  tools: 'את האירועים, המנות, ערכות ההגשה והסטים לסועד',
  dishes: 'את האירועים',
  menus: 'את האירועים',
};

/** "מחיקת הכול" of one table, or of the whole system (user 2026-12-30): what will be deleted, then a clear approval. */
@Component({
  selector: 'app-delete-all',
  standalone: true,
  imports: [CommonModule, FormsModule, ButtonModule, DialogModule, InputTextModule],
  templateUrl: './delete-all.component.html',
  styleUrls: ['./delete-all.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DeleteAllComponent {
  @Input({ required: true }) kind!: DeleteAllKind | 'system';
  /** With the article, as it is read in "מחיקת כל המוצרים": "המוצרים". */
  @Input({ required: true }) title!: string;
  /** A table: right after the deletion. The whole system: when the last message is closed. */
  @Output() deleted = new EventEmitter<void>();

  private readonly api = inject(ApiDeleteAllService);
  private readonly cdr = inject(ChangeDetectorRef);

  readonly confirmWord = CONFIRM_WORD;
  visible = false;
  busy: 'check' | 'delete' | null = null;
  preview: DeleteAllPreview | null = null;
  result: Partial<DeleteAllResult> | null = null;
  problem = '';
  restoreStock = true;
  resetSettings = false;
  typed = '';

  get note(): string { return NOTES[this.kind as DeleteAllKind] || ''; }
  get first(): string { return FIRST[this.kind as DeleteAllKind] || ''; }
  get canDelete(): boolean {
    return !this.busy && !this.result && (this.kind === 'system' ? this.typed.trim() === CONFIRM_WORD : !!this.preview?.count);
  }

  open(): void {
    this.preview = this.result = null;
    this.problem = this.typed = '';
    this.restoreStock = true;
    this.resetSettings = false;
    this.visible = true;
    if (this.kind !== 'system') {
      this.run('check', this.api.preview(this.kind), preview => this.preview = preview, 'לא ניתן לבדוק מה יימחק. יש לנסות שוב.');
    }
  }

  remove(): void {
    if (!this.canDelete) return;
    const failed = 'המחיקה לא בוצעה. יש לנסות שוב.';
    if (this.kind === 'system') {
      this.run('delete', this.api.deleteEverything(this.resetSettings), result => this.result = result, failed);
      return;
    }
    this.run('delete', this.api.deleteTable(this.kind, this.restoreStock && !!this.preview?.took_stock), result => {
      this.result = result;
      this.deleted.emit();
    }, failed);
  }

  closed(): void {
    if (this.kind === 'system' && this.result) this.deleted.emit();
  }

  private run<T>(step: 'check' | 'delete', request: Observable<T>, done: (value: T) => void, failed: string): void {
    this.busy = step;
    this.problem = '';
    request.pipe(finalize(() => { this.busy = null; this.cdr.markForCheck(); })).subscribe({
      next: done,
      error: error => this.problem = apiErrorMessage(error, failed),
    });
  }
}
