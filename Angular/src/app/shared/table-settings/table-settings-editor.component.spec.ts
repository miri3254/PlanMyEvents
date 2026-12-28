import { By } from '@angular/platform-browser';
import { TableSettingRowsComponent } from './table-setting-rows.component';
import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { MessageService } from 'primeng/api';
import { of } from 'rxjs';
import { ApiTableSettingService } from '../../services/api-table-setting.service';
import { ApiToolService } from '../../services/api-tool.service';
import { ApiCalculationSettingsService } from '../../services/api-calculation-settings.service';
import { TableSettingsEditorComponent } from './table-settings-editor.component';

describe('TableSettingsEditorComponent', () => {
  let fixture: ComponentFixture<TableSettingsEditorComponent>;
  let component: TableSettingsEditorComponent;
  const api = jasmine.createSpyObj('ApiTableSettingService', ['list', 'create', 'update', 'remove']);
  const kind = (id: number, group: string, extra = {}) => ({ id, name: `סט ${id}`, group, is_default: true, items: [], menu_names: [], default_profiles: [], ...extra });

  const row = (key: string, name: string, rowKind = key, split_to = '') => ({ key, name, kind: rowKind, split_to });
  const calculations = jasmine.createSpyObj('ApiCalculationSettingsService', ['load']);
  const original = [row('regular', 'אירוע רגיל'), row('sweet', 'שולחן מתוק'), row('shabbat', 'שבת', 'shabbat', 'shabbat_split'), row('shabbat_split', 'שבת מפוצלת')];

  beforeEach(async () => {
    calculations.load.and.returnValue(of({ config: { menu_rows: original } }));
    Object.values(api).forEach(spy => (spy as jasmine.Spy).calls.reset());
    api.list.and.returnValue(of([kind(1, 'disposable'), kind(2, 'real'), kind(3, 'tray')]));
    api.update.and.callFake((_id: number, changes: object) => of(changes));
    await TestBed.configureTestingModule({
      imports: [TableSettingsEditorComponent, NoopAnimationsModule],
      providers: [
        provideRouter([]), MessageService,
        { provide: ApiTableSettingService, useValue: api },
        { provide: ApiCalculationSettingsService, useValue: calculations },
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
    const rows: TableSettingRowsComponent = fixture.debugElement.queryAll(By.directive(TableSettingRowsComponent))[1].componentInstance;
    expect(rows.toolOptions[0].value).toBe(9);
  });

  it('saves a picked tool at once and leaves out a row without a tool', fakeAsync(() => {
    const set = component.kinds[0];
    fixture.detectChanges();
    const rows: TableSettingRowsComponent = fixture.debugElement.query(By.directive(TableSettingRowsComponent)).componentInstance;
    rows.add();
    rows.add();
    rows.pickTool(set.items[0], 8);
    tick(0);
    expect(api.update).toHaveBeenCalledOnceWith(1, { name: 'סט 1', items: [{ name: '', tool_id: 8, quantity: 1, quantity_basis: 'place_setting' }] });
    expect(set.items.length).toBe(2);
    tick(3000);
  }));

  it('gives a kind of menu its own default, and takes it from the set that had it', () => {
    component.kinds.push(kind(4, 'disposable', { is_default: false, default_profiles: ['sweet', 'shabbat'] }) as any);
    component.setDefault('disposable', original[1] as any, 1);
    expect(api.update.calls.mostRecent().args).toEqual([1, { default_profiles: ['sweet'] }]);
    expect(component.defaultOf('disposable', original[1] as any)!.id).toBe(1);
    expect(component.kinds[3].default_profiles).toEqual(['shabbat']);
    component.setDefault('disposable', original[2] as any, null);
    expect(api.update.calls.mostRecent().args).toEqual([4, { default_profiles: [] }]);
    expect(component.defaultOf('disposable', original[2] as any)).toBeUndefined();
  });

  it('shows a row that was added in another subject, and forgets a deleted one', () => {
    component.kinds.push(kind(4, 'disposable', { is_default: false, default_profiles: ['shabbat', 'row_old'] }) as any);
    const holiday = row('row_1', 'חג', 'shabbat');
    calculations.load.and.returnValue(of({ config: { menu_rows: [...original, holiday] } }));
    component.visible = true;
    fixture.detectChanges();
    const labels = [...fixture.nativeElement.querySelectorAll('.ts-defaults')].map((box: any) =>
      [...box.querySelectorAll('label span')].map((span: any) => span.textContent));
    expect(labels).toEqual(Array(2).fill(['ברירת מחדל', 'אירוע רגיל', 'שולחן מתוק', 'שבת', 'שבת מפוצלת', 'חג']));
    expect(component.kinds[3].default_profiles).toEqual(['shabbat']);
    expect(component.inherited('disposable', holiday as any)).toBe('ברירת המחדל: סט 4');
    expect(component.inherited('disposable', original[0] as any)).toBe('ברירת המחדל: סט 1');
    component.setDefault('disposable', holiday as any, 1);
    expect(api.update.calls.mostRecent().args).toEqual([1, { default_profiles: ['row_1'] }]);
  });

  it('starts another kind as a copy of the default', () => {
    component.kinds[0].items = [{ name: '', tool_id: 8, quantity: 2, quantity_basis: 'place_setting' }];
    api.create.and.callFake((data: object) => of(kind(5, 'disposable', { ...data, is_default: false })));
    component.addKind('disposable');
    expect(api.create.calls.mostRecent().args[0]).toEqual({ name: 'סט 2', group: 'disposable', items: component.kinds[0].items });
    expect(component.kindsOf('disposable').length).toBe(2);
  });
});
