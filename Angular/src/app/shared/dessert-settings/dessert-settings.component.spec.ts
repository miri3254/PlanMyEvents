import { TestBed } from '@angular/core/testing';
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
  });
  let api: jasmine.SpyObj<ApiDessertService>;
  let component: DessertSettingsComponent;

  beforeEach(() => {
    api = jasmine.createSpyObj('ApiDessertService', ['getConfig', 'saveConfig']);
    api.getConfig.and.callFake(() => of(config()));
    api.saveConfig.and.callFake(c => of({ ...c, updated_drafts: 2 }));
    TestBed.configureTestingModule({
      imports: [DessertSettingsComponent],
      providers: [MessageService, { provide: ApiDessertService, useValue: api },
        { provide: ApiProductService, useValue: { getProducts: () => of({ items: [] }) } }],
    });
    const fixture = TestBed.createComponent(DessertSettingsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('adds a dessert once and saves a name that was typed but not added', () => {
    component.newName = ' מוס ';
    component.add();
    expect(component.config!.items.length).toBe(1);
    component.newName = 'עוגה';
    component.save();
    expect(api.saveConfig.calls.mostRecent().args[0].items.map(i => i.name)).toEqual(['מוס', 'עוגה']);
    expect(component.dirty).toBeFalse();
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
});
