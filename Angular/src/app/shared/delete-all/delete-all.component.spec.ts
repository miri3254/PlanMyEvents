import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { of, throwError } from 'rxjs';
import { ApiDeleteAllService } from '../../services/api-delete-all.service';
import { DeleteAllComponent } from './delete-all.component';

describe('DeleteAllComponent', () => {
  let fixture: ComponentFixture<DeleteAllComponent>;
  let component: DeleteAllComponent;
  let api: jasmine.SpyObj<ApiDeleteAllService>;
  let deleted: jasmine.Spy;
  const kept = [{ name: 'קמח', used_in: 'מנה (לחם)' }];
  const dialogText = () => [...document.querySelectorAll('.p-dialog')].pop()?.textContent || '';

  function open(kind: string): void {
    fixture.componentRef.setInput('kind', kind);
    fixture.componentRef.setInput('title', 'המוצרים');
    component.open();
    fixture.detectChanges();
  }

  beforeEach(() => {
    api = jasmine.createSpyObj('ApiDeleteAllService', ['preview', 'deleteTable', 'deleteEverything']);
    TestBed.configureTestingModule({
      imports: [DeleteAllComponent, NoopAnimationsModule],
      providers: [{ provide: ApiDeleteAllService, useValue: api }],
    });
    fixture = TestBed.createComponent(DeleteAllComponent);
    component = fixture.componentInstance;
    deleted = jasmine.createSpy('deleted');
    component.deleted.subscribe(deleted);
  });

  it('says what will be deleted and what stays, and deletes only after approval', () => {
    api.preview.and.returnValue(of({ count: 4, kept, took_stock: 0 }));
    api.deleteTable.and.returnValue(of({ deleted: 4, kept, backup: 'before_delete_1.db' }));
    open('products');
    expect(dialogText()).toContain('4 פריטים יימחקו');
    expect(dialogText()).toContain('מנה (לחם)');
    expect(api.deleteTable).not.toHaveBeenCalled();
    component.remove();
    expect(api.deleteTable).toHaveBeenCalledOnceWith('products', false);
    expect(deleted).toHaveBeenCalledTimes(1);
    component.remove(); // a second click after it was done
    expect(api.deleteTable).toHaveBeenCalledTimes(1);
  });

  it('does not delete when everything is in use, or when the check failed', () => {
    api.preview.and.returnValue(of({ count: 0, kept, took_stock: 0 }));
    open('products');
    component.remove();
    api.preview.and.returnValue(throwError(() => ({ status: 0 })));
    component.open();
    component.remove();
    expect(component.problem).toContain('המערכת לא מגיבה');
    expect(api.deleteTable).not.toHaveBeenCalled();
  });

  it('returns stock only when some event took it', () => {
    api.preview.and.returnValue(of({ count: 2, kept: [], took_stock: 1 }));
    api.deleteTable.and.returnValue(of({ deleted: 2, kept: [], backup: null }));
    open('events');
    component.remove();
    expect(api.deleteTable).toHaveBeenCalledOnceWith('events', true);
  });

  it('empties the whole system only after the word was typed, and keeps the settings by default', () => {
    api.deleteEverything.and.returnValue(of({ backup: 'b.db' }));
    open('system');
    expect(api.preview).not.toHaveBeenCalled();
    component.typed = 'כן';
    component.remove();
    expect(api.deleteEverything).not.toHaveBeenCalled();
    component.typed = 'מחיקה ';
    component.remove();
    expect(api.deleteEverything).toHaveBeenCalledOnceWith(false);
    expect(deleted).not.toHaveBeenCalled(); // only when the message is closed
    component.closed();
    expect(deleted).toHaveBeenCalledTimes(1);
  });
});
