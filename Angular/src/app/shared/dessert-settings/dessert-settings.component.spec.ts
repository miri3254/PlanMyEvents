import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { MessageService } from 'primeng/api';
import { of, throwError } from 'rxjs';
import { DessertSettingsComponent } from './dessert-settings.component';
import { ApiDessertService } from '../../services/api-dessert.service';
import { ApiProductService } from '../../services/api-product.service';
import { DessertConfig } from '../../core/models/api.models';

describe('DessertSettingsComponent', () => {
  const config = (): DessertConfig => ({
    per_guest: 1.5, pricing_mode: 'included', price: 0,
    items: [{ id: 1, name: 'מוס', product_id: null, units_per_guest: null, client_price: 0, is_default: true }],
    sets: [{ id: 1, name: 'הסט הקבוע', is_default: true, items: [{ dessert_id: 1, percent: null }] }],
  });
  let api: jasmine.SpyObj<ApiDessertService>;
  let component: DessertSettingsComponent;

  beforeEach(() => {
    api = jasmine.createSpyObj('ApiDessertService', ['getConfig', 'saveConfig', 'preview']);
    api.preview.and.returnValue(of([{ set_id: 1, total: 150, quantities: { 1: 150 } }]));
    api.getConfig.and.callFake(() => of(config()));
    api.saveConfig.and.callFake(c => of({ ...c, updated_drafts: 2 }));
    TestBed.configureTestingModule({
      imports: [DessertSettingsComponent],
      providers: [MessageService, { provide: ApiDessertService, useValue: api },
        { provide: ApiProductService, useValue: { getProducts: () => of({ items: [
          { id: 7, name: 'עוגה', unit: 'יחידות' }, { id: 8, name: 'גלידה', unit: 'ליטר' }] }) } }, provideRouter([])],
    });
    const fixture = TestBed.createComponent(DessertSettingsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('adds a dessert from the stock, and a product only once', () => {
    component.newProduct = 7;
    component.add();
    component.save();
    expect(api.saveConfig.calls.mostRecent().args[0].items.map(i => [i.name, i.product_id])).toEqual([['מוס', null], ['עוגה', 7]]);
    expect(component.dirty).toBeFalse();
    expect(component.freeProducts.map(p => p.id)).toEqual([8]);
  });

  it('links an old dessert to a product and warns about a unit that is not counted', () => {
    const [item] = component.config!.items;
    component.link(item, 8);
    expect([item.name, item.product_id, component.dirty]).toEqual(['גלידה', 8, true]);
    expect(component.stockProblem(item)).toContain('ליטר');
  });

  it('keeps the edits when the server refuses, and drops them on cancel', () => {
    component.config!.items[0].name = 'מוס קפה';
    component.dirty = true;
    api.saveConfig.and.returnValue(throwError(() => ({ error: { detail: 'שגיאה' } })));
    component.save();
    expect(component.config!.items[0].name).toBe('מוס קפה');
    expect(component.dirty).toBeTrue();
    component.load();
    expect(component.config!.items[0].name).toBe('מוס');
  });

  it('does not save a dessert without a name', () => {
    component.config!.items[0].name = ' ';
    component.save();
    expect(api.saveConfig).not.toHaveBeenCalled();
  });

  it('puts a new dessert in the open set and keeps the percent of each set apart', () => {
    component.addSet();
    const festive = component.current!;
    component.toggle(festive, component.config!.items[0], true);
    component.entry(festive, component.config!.items[0])!.percent = 30;
    component.newProduct = 7;
    component.add();
    component.save();
    const saved = api.saveConfig.calls.mostRecent().args[0];
    const cake = saved.items[1].id!;
    expect(cake).toBeLessThan(0);
    expect(saved.sets.map(set => set.items)).toEqual([
      [{ dessert_id: 1, percent: null }], [{ dessert_id: 1, percent: 30 }, { dessert_id: cake, percent: null }]]);
  });

  it('always leaves one default set', () => {
    component.addSet();
    component.makeDefault(component.current!);
    component.removeSet(component.current!);
    expect(component.config!.sets.map(set => set.is_default)).toEqual([true]);
    expect(component.current).toBe(component.config!.sets[0]);
  });

  it('removing a dessert takes it out of its sets', () => {
    component.remove(0);
    expect(component.config!.sets[0].items).toEqual([]);
    expect(component.dirty).toBeTrue();
  });
});
