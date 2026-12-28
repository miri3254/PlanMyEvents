import { TestBed } from '@angular/core/testing';
import { MessageService } from 'primeng/api';
import { of, throwError } from 'rxjs';
import { CALCULATION_TABS, CalculationSettingsComponent, CalculationTab } from './calculation-settings.component';
import { ApiCalculationSettingsService } from '../../services/api-calculation-settings.service';
import { ApiDishService } from '../../services/api-dish.service';
import { ApiMenuService } from '../../services/api-menu.service';
import { ApiToolService } from '../../services/api-tool.service';
import { ApiProductService } from '../../services/api-product.service';
import { CalculationConfig } from '../../core/models/api.models';

describe('CalculationSettingsComponent', () => {
  const amounts = (value: number) => ({ regular: value, sweet: value, shabbat: value, shabbat_split: value });
  const waiters = (guests: number) => ({ guests, disposable: 2, real: 3 });
  const menus = () => [{ id: 1, name: 'חתונה', row: '', is_tray_menu: false }, { id: 2, name: 'שבת חתן', row: 'shabbat', is_tray_menu: false }];
  const config = (): CalculationConfig => ({
    menu_rows: [
      { key: 'regular', name: 'רגיל', kind: 'regular', split_to: '' }, { key: 'sweet', name: 'מתוק', kind: 'sweet', split_to: '' },
      { key: 'shabbat', name: 'שבת', kind: 'shabbat', split_to: 'shabbat_split' }, { key: 'shabbat_split', name: 'מפוצלת', kind: 'shabbat_split', split_to: '' }],
    default_row: 'regular',
    tables: { guests_per_table: 8, sweet_share: 0.5 },
    portions: { sweet: 3, tray: 3 },
    waiters: { regular: waiters(50), sweet: waiters(50), shabbat: waiters(70), shabbat_split: waiters(70) },
    drinks: { items: [], multipliers: amounts(1) },
    tablecloths: { portions_per_cloth: amounts(8), multipliers: amounts(1), spare_per: 0 },
    rolls: { per_portion: amounts(1), product_id: null },
    crackers: { portions_per_pack: amounts(0), product_id: null },
    sweet_dishes: [], garnishes: [],
    meat: [{ key: 'roulade', name: 'רולדה', portions_per_unit: 8, unit: 'ק"ג' }],
    rounding: { rolls: 'up', tablecloths: 'up', crackers: 'up', dishes: 'up', garnishes: 'none', waiters: 'up', meat: 'up' },
    general: { upcoming_days: 30, trend_months: 6, backups_kept: 14 },
    serving_texts: { rolls_vessel: 'קערה', crackers_vessel: 'קסרול', central_rule: 'כלי לשולחן' },
    fees: { percent: 2.2, vat_percent: 18, max_installments: 3 },
    setting_prices: { tray: { price: 35, per: 12 }, regular: { price: 0, per: 1 }, sweet_full_table: 0 },
    shopping: { reserve_percent: 0 }, events: { guest_change_days: 7 },
    fixed_items: [{ key: 'gloves', group: 'extras', name: 'כפפות', quantity: 1, unit: 'חבילה', basis: 'event', per: 1,
      menus: [], menu_ids: [], dish_ids: [], keywords: '', kosher: [], product_id: null, tool_id: null, notes: '' }],
  });
  let api: jasmine.SpyObj<ApiCalculationSettingsService>;
  let component: CalculationSettingsComponent;
  const createProduct = jasmine.createSpy('createProduct').and.callFake((product: any) => of({ id: 9, name: product.name }));

  beforeEach(() => {
    api = jasmine.createSpyObj('ApiCalculationSettingsService', ['load', 'save', 'usage']);
    api.usage.and.returnValue(of({ dishes: [{ id: 1, name: 'פילו' }, { id: 2, name: 'סיגרים' }, { id: 3, name: 'סלט' }], sweet_menu_dishes: [1, 3],
      menu_amounts: [{ dish_id: 1, menus: ['ערב'] }], meat_dishes: { roulade: ['רולדה בתנור'] } }));
    api.load.and.callFake(() => of({ config: config(), defaults: config(), menus: menus(), updated_drafts: 0 }));
    api.save.and.callFake(saved => of({ config: saved, defaults: config(), menus: menus(), updated_drafts: 2 }));
    TestBed.configureTestingModule({
      imports: [CalculationSettingsComponent],
      providers: [MessageService, { provide: ApiCalculationSettingsService, useValue: api },
        { provide: ApiProductService, useValue: { getProducts: () => of({ items: [
          { id: 1, name: 'כפפות ניטריל', unit: 'חבילה' }, { id: 2, name: 'פקאן', unit: 'ק"ג' }] }), createProduct } },
        { provide: ApiToolService, useValue: { getAllTools: () => of([{ id: 1, name: 'מצקת' }]) } },
        { provide: ApiDishService, useValue: { getDishes: () => of({ items: [] }) } },
        { provide: ApiMenuService, useValue: { getMenuTemplates: () => of([]) } }],
    });
    const fixture = TestBed.createComponent(CalculationSettingsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('shows every tab without an error', () => {
    const fixture = TestBed.createComponent(CalculationSettingsComponent);
    for (const key of CALCULATION_TABS) {
      fixture.componentInstance.tab = key;
      fixture.detectChanges();
      expect(fixture.nativeElement.querySelectorAll('.cs-card').length).toBeGreaterThan(0);
    }
  });

  it('does not save an empty number or a row without a name', () => {
    component.config!.tables.guests_per_table = null;
    component.changed();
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

  it('links dishes to a sweet table row, each dish to one row only', () => {
    component.addSweetDish();
    component.addSweetDish();
    const [first, second] = component.config!.sweet_dishes;
    first.name = 'פילו';
    second.name = 'אחר';
    expect(component.sweetWithoutRow.map(dish => dish.id)).toEqual([1, 3]);
    component.addDishTo(first, 1);
    component.addDishTo(first, 1);
    component.addDishTo(first, null);
    expect(first.dish_ids).toEqual([1]);
    expect(component.freeDishes.map(dish => dish.id)).toEqual([2, 3]);
    expect(component.sweetWithoutRow.map(dish => dish.id)).toEqual([3]);
    expect(component.menuAmounts(first)).toBe('פילו (ערב)');
    expect(component.meatDishes('roulade')).toBe('רולדה בתנור');
    component.removeDishFrom(first, 1);
    component.addDishTo(second, 1);
    component.save();
    expect(api.save.calls.mostRecent().args[0].sweet_dishes.map(row => row.dish_ids)).toEqual([[], [1]]);
  });

  it('does not save a kind of meat with 0', () => {
    component.addMeat();
    component.config!.meat[1].name = 'צלי';
    component.save();
    expect(api.save).not.toHaveBeenCalled();
  });

  it('keeps the edits when the server refuses', () => {
    component.config!.fees.percent = 5;
    component.changed();
    api.save.and.returnValue(throwError(() => ({ error: { detail: 'שגיאה' } })));
    component.save();
    expect(component.config!.fees.percent).toBe(5);
    expect(component.dirty).toBeTrue();
  });

  it('tells which parts have unsaved changes, and forgets a change that was put back', () => {
    const seen: CalculationTab[][] = [];
    component.unsaved.subscribe(tabs => seen.push(tabs));
    component.config!.rounding.rolls = 'down';
    component.config!.general.backups_kept = 3;
    component.changed();
    expect(seen.pop()).toEqual(['rounding', 'display']);
    component.config!.rounding.rolls = 'up';
    component.config!.general.backups_kept = 14;
    component.changed();
    expect(component.dirty).toBeFalse();
  });

  it('restores the original numbers of the open tab only', () => {
    component.tab = 'prices';
    component.config!.setting_prices.tray.price = 50;
    component.config!.meat[0].portions_per_unit = 9;
    component.restoreDefaults();
    expect(component.config!.setting_prices.tray.price).toBe(35);
    expect(component.config!.meat[0].portions_per_unit).toBe(9);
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

  it('a fixed item is chosen from the products and tools, with a unit the stock knows', () => {
    const [item] = component.config!.fixed_items;
    expect(component.unlinkedOf('extras')).toBe(1);
    component.setLink(item, 'p2');
    expect([item.name, item.product_id, item.tool_id, item.unit]).toEqual(['פקאן', 2, null, 'ק"ג']);
    component.setLink(item, 't1');
    expect([item.name, item.product_id, item.tool_id, item.unit]).toEqual(['מצקת', null, 1, 'יחידות']);
    expect(component.unlinkedOf('extras')).toBe(0);
    component.addFixed('extras');
    component.save();
    expect(api.save).not.toHaveBeenCalled();
  });

  it('opens an unlinked item in the stock and links it', () => {
    const [item] = component.config!.fixed_items;
    component.createInStock(item);
    expect(createProduct.calls.mostRecent().args[0]).toEqual(jasmine.objectContaining({ name: 'כפפות', unit: 'חבילה', quantity_in_stock: 0 }));
    expect(component.linkOf(item)).toBe('p9');
    expect(component.dirty).toBeTrue();
  });

  it('links a menu to a row and sends only the links that changed', () => {
    const [wedding, shabbat] = component.menus;
    component.link(wedding, 'sweet');
    expect(component.dirty).toBeTrue();
    expect(component.menusOf(component.config!.menu_rows[1])).toEqual([wedding]);
    component.save();
    expect(api.save.calls.mostRecent().args[1]).toEqual({ 1: 'sweet' });
    component.link(shabbat, '');
    component.link(shabbat, 'shabbat');
    expect(component.dirty).toBeFalse();
  });

  it('a new row starts with the numbers of the default row, and a deleted one frees its menus', () => {
    component.addMenuRow();
    const c = component.config!;
    const row = c.menu_rows[4];
    expect(c.waiters[row.key]).toEqual(waiters(50));
    c.waiters[row.key].guests = 10;
    expect(c.waiters['regular'].guests).toBe(50);
    component.save();
    expect(api.save).not.toHaveBeenCalled(); // no name yet
    component.link(component.menus[0], row.key);
    component.removeMenuRow(row);
    expect(component.menus[0].row).toBe('');
    expect(component.dirty).toBeFalse();
    component.removeMenuRow(c.menu_rows[0]);
    expect(c.menu_rows.length).toBe(4); // the default row stays
    component.removeMenuRow(c.menu_rows[3]);
    expect(c.menu_rows[2].split_to).toBe('');
  });

  it('the original numbers keep the rows, their menus and the linked products', () => {
    const c = component.config!;
    component.addMenuRow();
    const row = c.menu_rows[4];
    row.kind = 'shabbat';
    c.rolls.per_portion['sweet'] = 9;
    c.rolls.product_id = 5;
    component.tab = 'drinks';
    component.restoreDefaults();
    expect(component.config!.menu_rows).toContain(row);
    expect(component.config!.rolls).toEqual({ per_portion: { ...amounts(1), [row.key]: 1 }, product_id: 5 });
  });
});
