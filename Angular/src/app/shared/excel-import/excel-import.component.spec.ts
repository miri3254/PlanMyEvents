import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { of, throwError } from 'rxjs';
import { ApiExcelService, ExcelImportResult } from '../../services/api-excel.service';
import { ExcelImportComponent } from './excel-import.component';

const result = (changes: Partial<ExcelImportResult> = {}): ExcelImportResult => ({
  applied: false, errors: [], error_count: 0, warnings: [], warning_count: 0, backup: null,
  sheets: [{ key: 'products', title: 'מוצרים', created: 2, updated: 1, unchanged: 0, example_skipped: true,
    created_names: ['קמח', 'סוכר'], updated_names: ['שמן'] }],
  ...changes,
});

describe('ExcelImportComponent', () => {
  let fixture: ComponentFixture<ExcelImportComponent>;
  let component: ExcelImportComponent;
  let api: jasmine.SpyObj<ApiExcelService>;
  const file = new File(['x'], 'a.xlsx');
  const choose = () => component.onFileChosen({ files: [file], value: 'a.xlsx' } as unknown as HTMLInputElement);

  /** The newest dialog: one of an earlier test may still be closing. */
  const dialogText = () => [...document.querySelectorAll('.p-dialog')].pop()?.textContent || '';

  beforeEach(() => {
    api = jasmine.createSpyObj('ApiExcelService', ['downloadTemplate', 'check', 'import']);
    TestBed.configureTestingModule({
      imports: [ExcelImportComponent, NoopAnimationsModule],
      providers: [{ provide: ApiExcelService, useValue: api }],
    });
    fixture = TestBed.createComponent(ExcelImportComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('group', 'products');
    fixture.componentRef.setInput('title', 'מוצרים');
    component.open();
  });

  it('only checks a chosen file, and saves after approval', () => {
    api.check.and.returnValue(of(result()));
    api.import.and.returnValue(of(result({ applied: true })));
    const imported = jasmine.createSpy('imported');
    component.imported.subscribe(imported);
    choose();
    expect(api.check).toHaveBeenCalledOnceWith(file, 'products');
    expect(api.import).not.toHaveBeenCalled();
    expect(imported).not.toHaveBeenCalled();
    fixture.detectChanges();
    expect(dialogText()).toContain('2 יתווספו, 1 יתעדכנו');
    component.save();
    expect(api.import).toHaveBeenCalledOnceWith(file, 'products');
    expect(imported).toHaveBeenCalledTimes(1);
  });

  it('shows where the errors are and offers no save', () => {
    api.check.and.returnValue(of(result({
      error_count: 1, errors: [{ sheet: 'מוצרים', row: 4, column: 'כמות במלאי', message: 'יש להזין מספר' }] })));
    choose();
    fixture.detectChanges();
    const text = dialogText();
    expect(text).toContain('מוצרים, שורה 4, עמודה "כמות במלאי"');
    expect(text).not.toContain('אישור ושמירה');
  });

  it('shows the reason when the file cannot be read', () => {
    api.check.and.returnValue(throwError(() => ({ status: 422, error: { detail: 'צריך קובץ xlsx' } })));
    choose();
    expect(component.problem).toBe('צריך קובץ xlsx');
    expect(component.busy).toBeNull();
  });
});
