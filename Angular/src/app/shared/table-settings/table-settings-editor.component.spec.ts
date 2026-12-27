import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { MessageService } from 'primeng/api';
import { of } from 'rxjs';
import { ApiTableSettingService } from '../../services/api-table-setting.service';
import { ApiToolService } from '../../services/api-tool.service';
import { TableSettingsEditorComponent } from './table-settings-editor.component';

describe('TableSettingsEditorComponent', () => {
  let fixture: ComponentFixture<TableSettingsEditorComponent>;
  let component: TableSettingsEditorComponent;
  const api = jasmine.createSpyObj('ApiTableSettingService', ['list', 'create', 'update', 'remove']);
  const kind = (id: number, group: string, extra = {}) => ({ id, name: `סט ${id}`, group, is_default: true, items: [], menu_names: [], ...extra });

  beforeEach(async () => {
    Object.values(api).forEach(spy => (spy as jasmine.Spy).calls.reset());
    api.list.and.returnValue(of([kind(1, 'disposable'), kind(2, 'real'), kind(3, 'tray')]));
    api.update.and.callFake((_id: number, changes: object) => of(changes));
    await TestBed.configureTestingModule({
      imports: [TableSettingsEditorComponent, NoopAnimationsModule],
      providers: [
        provideRouter([]), MessageService,
        { provide: ApiTableSettingService, useValue: api },
        { provide: ApiToolService, useValue: { getAllTools: () => of([
          { id: 8, name: 'צלחת', sub_category: 'חד פעמי' }, { id: 9, name: 'צלחת חרסינה', sub_category: 'אמיתי' }]) } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(TableSettingsEditorComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('shows the three groups even when there is no menu', () => {
    const text = fixture.nativeElement.textContent;
    ['עריכת שולחן בחד פעמי', 'עריכת שולחן בכלים אמיתיים', 'חד פעמי ספייר לתפריט מגשים'].forEach(t => expect(text).toContain(t));
    expect(component.toolOptions('real')[0].value).toBe(9);
  });

  it('saves a picked tool at once and leaves out a row without a tool', fakeAsync(() => {
    const set = component.kinds[0];
    component.addRow(set);
    component.addRow(set);
    component.pickTool(set, set.items[0], 8);
    tick(0);
    expect(api.update).toHaveBeenCalledOnceWith(1, { name: 'סט 1', items: [{ name: '', tool_id: 8, quantity: 1, quantity_basis: 'place_setting' }] });
    expect(set.items.length).toBe(2);
    tick(3000);
  }));

  it('starts another kind as a copy of the default', () => {
    component.kinds[0].items = [{ name: '', tool_id: 8, quantity: 2, quantity_basis: 'place_setting' }];
    api.create.and.callFake((data: object) => of(kind(5, 'disposable', { ...data, is_default: false })));
    component.addKind('disposable');
    expect(api.create.calls.mostRecent().args[0]).toEqual({ name: 'סוג 2', group: 'disposable', items: component.kinds[0].items });
    expect(component.kindsOf('disposable').length).toBe(2);
  });
});
