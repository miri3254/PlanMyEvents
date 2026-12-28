import { ChangeDetectionStrategy, ChangeDetectorRef, Component, ElementRef, EventEmitter, Input, Output, ViewChild, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { finalize } from 'rxjs/operators';
import { ButtonModule } from 'primeng/button';
import { DialogModule } from 'primeng/dialog';
import { ApiExcelService, ExcelGroupKey, ExcelImportResult, ExcelMessage, ExcelSheetResult } from '../../services/api-excel.service';
import { apiErrorMessage } from '../../core/utils/api-error.util';

const SHOWN_MESSAGES = 50;
const SHOWN_NAMES = 30;

/**
 * "ייבוא מאקסל" for one subject, or for everything (user 2026-12-27): download the template, choose the
 * filled file, see what will be added and updated, and only then save.
 */
@Component({
  selector: 'app-excel-import',
  standalone: true,
  imports: [CommonModule, ButtonModule, DialogModule],
  templateUrl: './excel-import.component.html',
  styleUrls: ['./excel-import.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ExcelImportComponent {
  @Input({ required: true }) group!: ExcelGroupKey;
  /** What is imported, for the title and the file name: "מוצרים". */
  @Input({ required: true }) title!: string;
  @Input() primary = false;
  /** Something was saved: the screen should load its data again. */
  @Output() imported = new EventEmitter<ExcelImportResult>();
  @ViewChild('fileInput') private fileInput?: ElementRef<HTMLInputElement>;

  private readonly api = inject(ApiExcelService);
  private readonly cdr = inject(ChangeDetectorRef);

  visible = false;
  downloading = false;
  busy: 'check' | 'save' | null = null;
  file: File | null = null;
  result: ExcelImportResult | null = null;
  problem = '';

  open(): void {
    this.reset();
    this.visible = true;
    this.cdr.markForCheck();
  }

  reset(): void {
    this.file = null;
    this.result = null;
    this.problem = '';
  }

  download(): void {
    this.downloading = true;
    this.problem = '';
    this.api.downloadTemplate(this.group).pipe(finalize(() => { this.downloading = false; this.cdr.markForCheck(); })).subscribe({
      next: blob => {
        const link = document.createElement('a');
        link.href = URL.createObjectURL(blob);
        link.download = `תבנית ${this.title}.xlsx`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
      },
      error: () => this.problem = 'לא ניתן להוריד את התבנית. יש לוודא שהמערכת פועלת ולנסות שוב.',
    });
  }

  chooseFile(): void {
    this.fileInput?.nativeElement.click();
  }

  onFileChosen(input: HTMLInputElement): void {
    const file = input.files?.[0];
    input.value = ''; // so the same file, corrected, can be chosen again
    if (!file) return;
    this.reset();
    this.file = file;
    this.send('check');
  }

  save(): void {
    this.send('save');
  }

  private send(step: 'check' | 'save'): void {
    if (!this.file || this.busy) return;
    this.busy = step;
    this.problem = '';
    const request = step === 'check' ? this.api.check(this.file, this.group) : this.api.import(this.file, this.group);
    request.pipe(finalize(() => { this.busy = null; this.cdr.markForCheck(); })).subscribe({
      next: result => {
        this.result = result;
        if (result.applied) this.imported.emit(result);
      },
      error: err => {
        this.result = null;
        // The browser refuses to send a file that changed after it was chosen, and says only "no answer".
        this.problem = err?.status === 0
          ? 'הקובץ לא נשלח. אם הוא השתנה אחרי שנבחר, צריך לבחור אותו שוב. אם לא, כדאי לוודא שהמערכת פועלת.'
          : apiErrorMessage(err, 'לא ניתן לקרוא את הקובץ.');
      },
    });
  }

  get created(): number { return this.sum('created'); }
  get updated(): number { return this.sum('updated'); }
  get unchanged(): number { return this.sum('unchanged'); }
  get hasChanges(): boolean { return this.created + this.updated > 0; }

  private sum(key: 'created' | 'updated' | 'unchanged'): number {
    return (this.result?.sheets || []).reduce((total, sheet) => total + sheet[key], 0);
  }

  names(names: string[]): string {
    const more = names.length - SHOWN_NAMES;
    return names.slice(0, SHOWN_NAMES).join(', ') + (more > 0 ? ` ועוד ${more}` : '');
  }

  shown(messages: ExcelMessage[]): ExcelMessage[] {
    return messages.slice(0, SHOWN_MESSAGES);
  }

  place(message: ExcelMessage): string {
    return [message.sheet, message.row ? `שורה ${message.row}` : '', message.column ? `עמודה "${message.column}"` : '']
      .filter(Boolean).join(', ');
  }

  trackSheet = (_: number, sheet: ExcelSheetResult) => sheet.key;
}
