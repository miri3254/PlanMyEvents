import { TestBed } from '@angular/core/testing';
import { MessageService } from 'primeng/api';
import { of, throwError } from 'rxjs';
import { CalculationSettingsComponent } from './calculation-settings.component';
import { ApiCalculationSettingsService } from '../../services/api-calculation-settings.service';
import { ApiProductService } from '../../services/api-product.service';
import { CalculationConfig } from '../../core/models/api.models';

describe('CalculationSettingsComponent', () => {
  const amounts = (value: number) => ({ regular: value, sweet: value, shabbat: value, shabbat_split: value });
  const config = (): CalculationConfig => ({
    tables: { guests_per_table: 8, sweet_share: 0.5 },
    waiters: { regular: { guests: 50, disposable: 2, real: 3 }, shabbat: { guests: 70, disposable: 3, real: 4 } },
    drinks: { items: [], multipliers: amounts(1) },
    tablecloths: { portions_per_cloth: amounts(8), multipliers: amounts(1), spare_per: 0 },
    rolls: { per_portion: amounts(1) },
    crackers: { portions_per_pack: amounts(0) },
    sweet_dishes: [], garnishes: [],
    meat: { cholent_beef: 1, main_beef: 1, roulade: 1, chicken_breast: 1 },
    fees: { percent: 2.2, vat_percent: 18, max_installments: 3 },
    setting_prices: { tray: { price: 35, per: 12 }, regular: { price: 0, per: 1 }, sweet_full_table: 0 },
    shopping: { reserve_percent: 0 }, events: { guest_change_days: 7 },
    fixed_items: [{ key: 'gloves', group: 'extras', name: 'כפפות', quantity: 1, unit: 'חבילה', basis: 'event', per: 1,
      menus: [], keywords: '', kosher: [], product_id: null, notes: '' }],
  });
  let api: jasmine.SpyObj<ApiCalculationSettingsService>;
  let component: CalculationSettingsComponent;

  beforeEach(() => {
    api = jasmine.createSpyObj('ApiCalculationSettingsService', ['load', 'save']);
    api.load.and.callFake(() => of({ config: config(), defaults: config(), updated_drafts: 0 }));
    api.save.and.callFake(saved => of({ config: saved, defaults: config(), updated_drafts: 2 }));
    TestBed.configureTestingModule({
      imports: [CalculationSettingsComponent],
      providers: [MessageService, { provide: ApiCalculationSettingsService, useValue: api },
        { provide: ApiProductService, useValue: { getProducts: () => of({ items: [] }) } }],
    });
    const fixture = TestBed.createComponent(CalculationSettingsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('shows every tab without an error', () => {
    const fixture = TestBed.createComponent(CalculationSettingsComponent);
    for (const { key } of component.tabs) {
      fixture.componentInstance.tab = key;
      fixture.detectChanges();
      expect(fixture.nativeElement.querySelectorAll('.cs-card').length).toBeGreaterThan(0);
    }
  });

  it('does not save an empty number or a row without a name', () => {
    component.config!.tables.guests_per_table = null;
    component.save();
    component.config!.tables.guests_per_table = 10;
    component.addDrink();
    component.save();
    expect(api.save).not.toHaveBeenCalled();
    component.config!.drinks.items[0].name = 'לימונדה';
    component.save();
    expect(api.save.calls.mostRecent().args[0].tables.guests_per_table).toBe(10);
    expect(component.dirty).toBeFalse();
  });

  it('keeps the edits when the server refuses', () => {
    component.config!.fees.percent = 5;
    component.changed();
    api.save.and.returnValue(throwError(() => ({ error: { detail: 'שגיאה' } })));
    component.save();
    expect(component.config!.fees.percent).toBe(5);
    expect(component.dirty).toBeTrue();
  });

  it('restores the original numbers of the open tab only', () => {
    component.config!.setting_prices.tray.price = 50;
    component.config!.meat.roulade = 9;
    component.restoreDefaults();
    expect(component.config!.setting_prices.tray.price).toBe(35);
    expect(component.config!.meat.roulade).toBe(9);
  });

  it('an item for all menus is stored as an empty list, and never for none', () => {
    const [item] = component.config!.fixed_items;
    component.setMenu(item, 'tray', false);
    expect(item.menus).toEqual(['regular', 'sweet', 'shabbat']);
    component.setMenu(item, 'tray', true);
    expect(item.menus).toEqual([]);
    for (const key of ['regular', 'sweet', 'shabbat', 'tray']) component.setMenu(item, key, false);
    expect(item.menus).toEqual(['tray']);
  });
});
