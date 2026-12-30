import { ApiCalculationSettingsService } from '../../services/api-calculation-settings.service';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { ApiTableSettingService } from '../../services/api-table-setting.service';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { of, throwError } from 'rxjs';

import { MenusComponent } from './menus.component';
import { ApiMenuService } from '../../services/api-menu.service';
import { ApiDishService } from '../../services/api-dish.service';
import { MessageService, ConfirmationService } from 'primeng/api';
import { ApiSaveCheckService } from '../../services/api-save-check.service';
import { MenuTemplate } from '../../models/menu.model';

const makeMenuTemplate = (overrides: Partial<MenuTemplate> = {}): MenuTemplate => ({
  id: 1,
  name: 'תפריט בשרי',
  description: 'תיאור תפריט',
  min_guests: 50,
  base_price_per_guest: 120,
  real_dishes_extra_per_guest: undefined,
  is_tray_menu: false,
  kosher_type: 'בשרי',
  sub_meals: [],
  tablecloth_profile: 'regular',
  categories: [],
  ...overrides
});

describe('MenusComponent', () => {
  const settings = jasmine.createSpyObj('ApiTableSettingService', ['list', 'create', 'update']);
  let component: MenusComponent;
  let fixture: ComponentFixture<MenusComponent>;
  let mockMenuService: jasmine.SpyObj<ApiMenuService>;
  let mockDishService: jasmine.SpyObj<ApiDishService>;

  beforeEach(async () => {
    mockMenuService = jasmine.createSpyObj('ApiMenuService', [
      'getMenuTemplates',
      'createMenuTemplate',
      'updateMenuTemplate',
      'deleteMenuTemplate', 'updateDishMapping'
    ]);
    mockDishService = jasmine.createSpyObj('ApiDishService', ['getDishes', 'getAllDishes']);

    mockMenuService.getMenuTemplates.and.returnValue(of([]));
    mockDishService.getDishes.and.returnValue(of({ items: [], total: 0 } as any));

    const plate = { name: 'צלחת', tool_id: 8, quantity: 1, quantity_basis: 'place_setting' };
    settings.list.and.returnValue(of([
      { id: 1, name: 'רגיל', group: 'disposable', is_default: true, items: [plate], menu_names: [], default_profiles: [] },
      { id: 4, name: 'חגיגי', group: 'disposable', is_default: false, items: [plate], menu_names: ['תפריט בשרי'], default_profiles: [] },
      { id: 5, name: 'מתוק', group: 'disposable', is_default: false, items: [plate], menu_names: [], default_profiles: ['sweet'] },
    ]));
    settings.create.and.callFake((set: object) => of({ ...set, id: 9, menu_names: [], default_profiles: [] }));
    settings.update.and.callFake((id: number, set: object) => of({ ...set, id, name: 'חגיגי', group: 'disposable', menu_names: ['תפריט בשרי'], default_profiles: [] }));
    settings.create.calls.reset();
    settings.update.calls.reset();

    await TestBed.configureTestingModule({
      imports: [
        MenusComponent,
        NoopAnimationsModule
      ],
      providers: [
        provideHttpClient(), provideHttpClientTesting(),
        { provide: ApiTableSettingService, useValue: settings },
        { provide: ApiCalculationSettingsService, useValue: { load: () => of({ config: { default_row: 'regular', menu_rows: ['regular', 'sweet', 'shabbat'].map(key => ({ key, name: key, kind: key, split_to: '' })) } }) } },
        { provide: ApiMenuService, useValue: mockMenuService },
        { provide: ApiDishService, useValue: mockDishService },
        MessageService,
        { provide: ApiSaveCheckService, useValue: { confirmThen: (_c: unknown, _checks: unknown, save: () => void) => save() } },
        ConfirmationService,
        provideRouter([])
      ]
    }).compileComponents();

    fixture = TestBed.createComponent(MenusComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('keeps the table-setting kind of the menu and saves another choice', () => {
    const menu = makeMenuTemplate({ disposable_setting_id: 4 });
    component.openEditForm(menu);
    expect(component.settingOptions.disposable.map(o => o.value)).toEqual([null, 1, 4, 5]);
    expect(component.settingOptions.tray).toEqual([{ label: 'ברירת מחדל', value: null }]);
    component.menuForm.settingIds.real = 7;
    mockMenuService.updateMenuTemplate.and.returnValue(of(menu));
    component.submitForm();
    expect(mockMenuService.updateMenuTemplate.calls.mostRecent().args[1]).toEqual(
      jasmine.objectContaining({ disposable_setting_id: 4, real_setting_id: 7, tray_setting_id: null }));
  });

  it('shows the default of the chosen kind of menu', () => {
    component.openEditForm(makeMenuTemplate({ tablecloth_profile: 'sweet' }));
    expect(component.settingOptions.disposable[0].label).toBe('ברירת מחדל (מתוק)');
    component.menuForm.calcProfile = 'regular';
    component.buildSettingOptions();
    expect(component.settingOptions.disposable[0].label).toBe('ברירת מחדל (רגיל)');
  });

  it('changing the tools of a shared set makes a new set for this menu', () => {
    const menu = makeMenuTemplate();
    mockMenuService.updateMenuTemplate.and.returnValue(of(menu));
    component.openEditForm(menu);
    component.editSetting('disposable');
    component.settingDrafts['disposable']![0].quantity = 2;
    component.submitForm();
    expect(settings.update).not.toHaveBeenCalled();
    expect(settings.create.calls.mostRecent().args[0]).toEqual({ name: 'תפריט בשרי', group: 'disposable',
      items: [{ name: 'צלחת', tool_id: 8, quantity: 2, quantity_basis: 'place_setting' }] });
    expect(mockMenuService.updateMenuTemplate.calls.mostRecent().args[1].disposable_setting_id).toBe(9);
  });

  it('changing the tools of a set that only this menu uses changes that set', () => {
    const menu = makeMenuTemplate({ disposable_setting_id: 4 });
    mockMenuService.updateMenuTemplate.and.returnValue(of(menu));
    component.openEditForm(menu);
    component.editSetting('disposable');
    component.submitForm();
    expect(settings.create).not.toHaveBeenCalled();
    expect(settings.update.calls.mostRecent().args[0]).toBe(4);
    expect(mockMenuService.updateMenuTemplate.calls.mostRecent().args[1].disposable_setting_id).toBe(4);
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('keeps the calculation type chosen for the menu when editing it', () => {
    const menu = makeMenuTemplate({ tablecloth_profile: 'shabbat' });
    component.openEditForm(menu);
    component.menuForm.name = 'שם חדש';
    mockMenuService.updateMenuTemplate.and.returnValue(of(menu));
    component.submitForm();
    expect(mockMenuService.updateMenuTemplate).toHaveBeenCalledWith(1,
      jasmine.objectContaining({ name: 'שם חדש' }));
    expect(mockMenuService.updateMenuTemplate.calls.mostRecent().args[1].tablecloth_profile).toBe('shabbat');
  });

  it('should load menus on init', () => {
    expect(mockMenuService.getMenuTemplates).toHaveBeenCalled();
  });

  it('should set loading to false after menus are loaded', () => {
    expect(component.loading).toBeFalse();
  });

  it('should filter menus by search term', () => {
    component.menus = [
      makeMenuTemplate({ id: 1, name: 'תפריט בשרי' }),
      makeMenuTemplate({ id: 2, name: 'תפריט חלבי' })
    ];

    component.searchTerm = 'בשרי';
    component.applyFilter();

    expect(component.filteredMenus.length).toBe(1);
    expect(component.filteredMenus[0].name).toBe('תפריט בשרי');
  });

  it('should show all menus when search term is empty', () => {
    component.menus = [
      makeMenuTemplate({ id: 1, name: 'תפריט בשרי' }),
      makeMenuTemplate({ id: 2, name: 'תפריט חלבי' })
    ];

    component.searchTerm = '';
    component.applyFilter();

    expect(component.filteredMenus.length).toBe(2);
  });

  it('should open create form with empty values', () => {
    component.openCreateForm();
    expect(component.menuFormVisible).toBeTrue();
    expect(component.menuFormMode).toBe('create');
    expect(component.menuForm.name).toBe('');
  });

  it('should open edit form with existing menu values', () => {
    const menu = makeMenuTemplate({ id: 3, name: 'תפריט שבת', min_guests: 100 });
    component.openEditForm(menu);
    expect(component.menuFormVisible).toBeTrue();
    expect(component.menuFormMode).toBe('edit');
    expect(component.menuForm.name).toBe('תפריט שבת');
    expect(component.menuForm.minGuests).toBe(100);
  });

  it('should close form and reset when closeForm is called', () => {
    component.menuFormVisible = true;
    component.menuForm.name = 'תפריט זמני';
    component.closeForm();
    expect(component.menuFormVisible).toBeFalse();
    expect(component.menuForm.name).toBe('');
  });

  it('should return false for isFormValid when name is empty', () => {
    component.menuForm.name = '';
    expect(component.isFormValid()).toBeFalse();
  });

  it('should return true for isFormValid when required fields are filled', () => {
    component.menuForm.name = 'תפריט תקין';
    component.menuForm.minGuests = 10;
    expect(component.isFormValid()).toBeTrue();
  });

  it('should show error when loadMenus fails', () => {
    mockMenuService.getMenuTemplates.and.returnValue(throwError(() => new Error('שגיאת שרת')));
    component.loadMenus();
    expect(component.loading).toBeFalse();
  });

  it('round trips a per-menu serving default without changing the dish globally', () => {
    const dish = {id: 10, is_upgrade: false, default_serving_mode: 'personal'};
    component.openDishEdit(dish);
    component.dishEditMap[10].default_serving_mode = 'central';
    mockMenuService.updateDishMapping.and.returnValue(of({} as any));
    component.saveDishEdit(dish);
    expect(mockMenuService.updateDishMapping).toHaveBeenCalledWith(10, jasmine.objectContaining({default_serving_mode: 'central'}));
    expect(dish.default_serving_mode).toBe('central');
  });

  it('"select all" takes only the dishes that are shown, and a second press takes them off', () => {
    const dishes = [{ id: 1, name: 'סלט כרוב' }, { id: 2, name: 'סלט גזר' }, { id: 3, name: 'קוגל' }] as any[];
    component.filteredPickerDishes = dishes.slice(0, 2);  // after a search
    component.toggleAllPicker();
    expect(component.selectedPickerDishes.map(dish => dish.id)).toEqual([1, 2]);
    component.filteredPickerDishes = dishes;
    expect(component.allPickerSelected).toBeFalse();
    component.toggleAllPicker();
    expect(component.selectedPickerDishes.length).toBe(3);
    component.toggleAllPicker();
    expect(component.selectedPickerDishes).toEqual([]);
  });

  it('starts the surcharge of an upgrade from the price on the dish, and keeps a typed one', () => {
    const dish: any = { id: 12, is_upgrade: false, dish_client_price: 18 };
    component.openDishEdit(dish);
    component.setDishUpgrade(dish, true);
    expect(component.dishEditMap[12].extra_charge).toBe(18);
    component.dishEditMap[12].extra_charge = 25;
    component.setDishUpgrade(dish, false);
    component.setDishUpgrade(dish, true);
    expect(component.dishEditMap[12].extra_charge).toBe(25);
  });

  it('saves the amounts and the tray of one dish', () => {
    const dish: any = { id: 11, is_upgrade: false };
    component.openDishEdit(dish);
    Object.assign(component.dishEditMap[11], { units_per_guest: 1.5, tray_quantity: 20, tray_packaging: ' קופסה ' });
    mockMenuService.updateDishMapping.and.returnValue(of({} as any));
    component.saveDishEdit(dish);
    expect(mockMenuService.updateDishMapping).toHaveBeenCalledWith(11, jasmine.objectContaining({ units_per_guest: 1.5, tray_quantity: 20, tray_price: null, tray_packaging: 'קופסה' }));
    expect(dish.tray_quantity).toBe(20);
  });

  it('sets the amounts of a sweet table in the menu, shared or missing', () => {
    const kugel: any = { id: 1, dish_name: 'קוגל', units_per_guest: 1 / 3 }, cholent: any = { id: 2, dish_name: "צ'ולנט", units_per_guest: 0.5 };
    const rice: any = { id: 3, dish_name: 'אורז' }, salad: any = { id: 4, dish_name: 'סלט' };
    const hot = { dish_mappings: [kugel, cholent, rice] }, salads = { dish_mappings: [salad] };
    component.selectedMenu = { calculation_kind: 'sweet', is_tray_menu: false, categories: [hot, salads] } as any;
    expect(component.dishAmounts(kugel)).toBe('יחידה לכל 3 סועדים');
    expect(component.missingAmount(rice, hot)).toBeTrue();
    expect(component.missingAmount(salad, salads)).toBeFalse();  // no salad has an amount: they are made by the bowl
    expect(component.shareOptions(cholent)).toEqual([kugel]);

    mockMenuService.updateDishMapping.and.returnValue(of({} as any));
    component.openDishEdit(cholent);
    component.dishEditMap[2].shares_with_id = 1;
    component.saveDishEdit(cholent);
    expect(mockMenuService.updateDishMapping).toHaveBeenCalledWith(2, jasmine.objectContaining({ units_per_guest: 1 / 3, shares_with_id: 1 }));
    expect(component.dishAmounts(cholent)).toBe('יחידה לכל 3 סועדים, מתחלק עם קוגל');

    component.openDishEdit(kugel);
    component.dishEditMap[1].units_per_guest = 0.25;
    component.saveDishEdit(kugel);
    expect(cholent.units_per_guest).toBe(0.25);
  });

  it('asks for units per guest only where they are used, or where an old amount still counts', () => {
    const kind = (calculation_kind: string) => component.selectedMenu = { id: 1, calculation_kind, is_tray_menu: calculation_kind === 'tray', categories: [] } as any;
    const shown = (key: string) => { kind(key); return component.countsPerGuest; };
    expect(['regular', 'shabbat', 'sweet', 'tray'].map(shown)).toEqual([true, true, false, false]);
    component.openCategoryEdit({ id: 3, name_hebrew: 'חמים', units_per_guest: 2 } as any);
    expect(component.categoryHasUnits).toBeTrue();
    component.openCategoryEdit({ id: 4, name_hebrew: 'קינוחים' } as any);
    expect(component.categoryHasUnits).toBeFalse();
  });
});
