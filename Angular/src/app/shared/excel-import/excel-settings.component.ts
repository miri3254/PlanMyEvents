import { ChangeDetectionStrategy, ChangeDetectorRef, Component, EventEmitter, OnInit, Output, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ApiExcelService, ExcelGroup } from '../../services/api-excel.service';
import { ExcelImportComponent } from './excel-import.component';

/** Settings → ייבוא מאקסל: one large workbook for the whole system, and a card for each subject. */
@Component({
  selector: 'app-excel-settings',
  standalone: true,
  imports: [CommonModule, ExcelImportComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="card all">
      <div>
        <h3>קובץ אחד לכל המערכת</h3>
        <p>חוברת אקסל אחת עם גיליון לכל נושא: {{ allSheets }}. ממלאים רק את הגיליונות שצריך, ומעלים הכול בפעם אחת.</p>
      </div>
      <app-excel-import group="all" title="כל המערכת" [primary]="true" (imported)="imported.emit()"></app-excel-import>
    </section>
    <h3 class="subtitle">או כל נושא בנפרד</h3>
    <p class="failed" *ngIf="failed" role="alert">לא ניתן לטעון את רשימת הנושאים. כדאי לרענן את המסך.</p>
    <div class="cards">
      <section class="card" *ngFor="let group of groups">
        <div>
          <h4>{{ group.title }}</h4>
          <ul><li *ngFor="let sheet of group.sheets"><strong>{{ sheet.title }}</strong><span>{{ sheet.hint }}</span></li></ul>
        </div>
        <app-excel-import [group]="group.key" [title]="group.title" (imported)="imported.emit()"></app-excel-import>
      </section>
    </div>`,
  styles: [`
    :host { display: grid; gap: 1rem; }
    h3, h4 { margin: 0; }
    p { margin: .3rem 0 0; max-width: 75ch; color: var(--muted-foreground); line-height: 1.55; }
    .card { display: flex; flex-direction: column; align-items: flex-start; justify-content: space-between; gap: 1rem;
      min-width: 0; padding: 1.25rem 1.4rem; border: 1px solid var(--border); border-radius: var(--radius-lg);
      background: var(--card-bg); box-shadow: var(--shadow-xs); }
    .all { border-color: var(--primary-border); background: var(--gradient-surface); }
    .cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 1rem; }
    .subtitle { margin-top: .5rem; }
    ul { display: grid; gap: .5rem; margin: .7rem 0 0; padding: 0; list-style: none; }
    li { display: grid; font-size: .92rem; }
    li span { color: var(--muted-foreground); }
    .failed { color: var(--danger-dark); }
  `],
})
export class ExcelSettingsComponent implements OnInit {
  @Output() imported = new EventEmitter<void>();
  private readonly api = inject(ApiExcelService);
  private readonly cdr = inject(ChangeDetectorRef);
  groups: ExcelGroup[] = [];
  failed = false;

  get allSheets(): string {
    return this.groups.map(group => group.title).join(', ');
  }

  ngOnInit(): void {
    this.api.getGroups().subscribe({
      next: groups => { this.groups = groups; this.cdr.markForCheck(); },
      error: () => { this.failed = true; this.cdr.markForCheck(); },
    });
  }
}
