import { MenuCalculationRow } from '../../core/models/api.models';
import { settingOfRow } from '../../shared/table-settings/default-setting.util';
import { ApiCalculationSettingsService } from '../../services/api-calculation-settings.service';
import { RouterLink } from '@angular/router';
import { ApiTableSettingService } from '../../services/api-table-setting.service';
import { TableSettingGroup, TableSettingItem, TableSettingKind } from '../../models/menu.model';
import { Component, OnInit, OnDestroy } from '@angular/core';
import { ExcelImportComponent } from '../../shared/excel-import/excel-import.component';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Observable, Subject, concatMap, from, takeUntil, take, tap, toArray } from 'rxjs';
import { ApiToolService } from '../../services/api-tool.service';
import { ApiTool } from '../../core/models/api.models';
import { TableSettingRowsComponent, rowsToSave, setSummary } from '../../shared/table-settings/table-setting-rows.component';

import { TableModule } from 'primeng/table';
import { ButtonModule } from 'primeng/button';
import { DialogModule } from 'primeng/dialog';
import { InputTextModule } from 'primeng/inputtext';
import { InputNumberModule } from 'primeng/inputnumber';
import { SelectModule } from 'primeng/select';
import { AutoCompleteModule } from 'primeng/autocomplete';
import { ToastModule } from 'primeng/toast';
import { ConfirmDialogModule } from 'primeng/confirmdialog';
import { TagModule } from 'primeng/tag';
import { CheckboxModule } from 'primeng/checkbox';
import { PanelModule } from 'primeng/panel';
import { TooltipModule } from 'primeng/tooltip';
import { BadgeModule } from 'primeng/badge';
import { DividerModule } from 'primeng/divider';
import { MessageService, ConfirmationService } from 'primeng/api';

import { ApiMenuService } from '../../services/api-menu.service';
import { apiErrorMessage } from '../../core/utils/api-error.util';
import { ApiDishService } from '../../services/api-dish.service';
import {
  MenuTemplate,
  MenuTemplateCreate,
  MenuTemplateUpdate,
  MenuCategory,
  DishMenuMappingCreate
} from '../../models/menu.model';

/** By TableSettingGroup; the template gives the group as a plain text. */
type ByGroup<T> = Record<TableSettingGroup, T> & Record<string, T>;

interface MenuFormModel {
  /** The per-guest tool set chosen for each group; null = the default. */
  settingIds: ByGroup<number | null>;
  id?: number;
  name: string;
  description: string;
  minGuests: number;
  basePricePerGuest: number | null;
  realDishesExtraPerGuest: number | null;  // תוספת כלים אמיתיים לסועד
  isTrayMenu: boolean;
  settingSurcharge: boolean | null;  // null = only when it is a tray menu
  trayTablecloths: number | null;  // tray menu; null = the Settings default
  kosherType: string;  // בשרי/חלבי/פרווה
  calcProfile: string;  // key of a calculation row in Settings; '' = the default row
}

@Component({
  selector: 'app-menus',
  standalone: true,
  imports: [
    ExcelImportComponent,
    TableSettingRowsComponent,
    RouterLink,
    CommonModule,
    FormsModule,
    TableModule,
    ButtonModule,
    DialogModule,
    InputTextModule,
    InputNumberModule,
    SelectModule,
    AutoCompleteModule,
    ToastModule,
    ConfirmDialogModule,
    TagModule,
    CheckboxModule,
    PanelModule,
    TooltipModule,
    BadgeModule,
    DividerModule
  ],
  providers: [MessageService, ConfirmationService],
  templateUrl: './menus.component.html',
  styleUrls: ['./menus.component.scss']
})
export class MenusComponent implements OnInit, OnDestroy {
  menus: MenuTemplate[] = [];
  settingOptions: ByGroup<{ label: string; value: number | null }[]> = { disposable: [], real: [], tray: [] };
  settingKinds: TableSettingKind[] = [];
  /** Tools changed here for this menu; saved together with the menu. */
  settingDrafts: Record<string, TableSettingItem[] | undefined> = {};
  tools: ApiTool[] = [];
  /** The menu's name before the edit: how the sets know it. */
  private savedMenuName = '';
  filteredMenus: MenuTemplate[] = [];
  loading = false;

  // Dialog state
  menuFormVisible = false;
  menuFormMode: 'create' | 'edit' = 'create';
  menuForm!: MenuFormModel;
  menuFormSubmitting = false;

  // Detail dialog
  selectedMenu: MenuTemplate | null = null;
  detailVisible = false;

  // Filter
  searchTerm = '';
  selectedFilter: string = 'all';

  // Dish picker state
  dishPickerVisible = false;
  dishPickerCategory: any = null;
  dishPickerSearch = '';
  allDishes: any[] = [];
  filteredPickerDishes: any[] = [];
  selectedPickerDishes: any[] = [];  // Multi-select - dishes selected in picker
  dishPickerSubmitting = false;      // Loading state for adding multiple dishes
  dishEditMap: Record<number, { is_upgrade: boolean; extra_charge: number | null; default_serving_mode: "personal" | "central" | null;
    units_per_guest: number | null; shares_with_id: number | null; tray_quantity: number | null; tray_price: number | null; tray_cost: number | null; tray_packaging: string | null }> = {};

  // Kosher type options for menu form
  // How drinks, rolls and tablecloths are calculated for events on this menu
  calcProfileOptions: { label: string; value: string }[] = [{ label: 'ברירת המחדל מההגדרות', value: '' }];
  private calcRows: MenuCalculationRow[] = [];
  private defaultCalcRow = '';

  kosherTypeOptions = [
    { label: 'בשרי', value: 'בשרי' },
    { label: 'חלבי', value: 'חלבי' },
    { label: 'פרווה', value: 'פרווה' }
  ];

  // Sub-meal form state
  subMealFormVisible = false;
  subMealFormSubmitting = false;
  subMealForm = {
    name: '',
    displayOrder: 0,
    isSplittable: false,
    splitExtraCharge: null as number | null
  };

  // Category form state
  categoryFormVisible = false;
  categoryFormSubmitting = false;
  editingCategoryId: number | null = null;
  categoryForm = {
    nameHebrew: '',
    subMealId: null as number | null,
    quota: null as number | null,
    displayOrder: 0,
    trayQuantity: null as number | null,
    trayPrice: null as number | null,
    trayCost: null as number | null,
    unitsPerGuest: null as number | null
  };
  subMealsForSelect: { label: string; value: number }[] = [];

  private readonly destroy$ = new Subject<void>();


  constructor(
    private readonly tableSettingService: ApiTableSettingService,
    private readonly toolService: ApiToolService,
    private readonly menuService: ApiMenuService,
    private readonly dishService: ApiDishService,
    private readonly messageService: MessageService,
    private readonly confirmationService: ConfirmationService,
    private readonly calculationSettings: ApiCalculationSettingsService
  ) {
    this.menuForm = this.getEmptyForm();
  }

  ngOnInit(): void {
    this.loadMenus();
    this.loadCalculationRows();
  }

  /** The calculation rows of Settings: how drinks, rolls, tablecloths, matzot and waiters are counted. */
  private loadCalculationRows(): void {
    this.calculationSettings.load().pipe(takeUntil(this.destroy$)).subscribe({
      next: ({ config }) => {
        this.calcRows = config.menu_rows;
        this.defaultCalcRow = config.default_row;
        const name = this.calcRows.find(row => row.key === config.default_row)?.name || '';
        this.calcProfileOptions = [{ label: `ברירת המחדל (${name})`, value: '' },
          ...this.calcRows.map(row => ({ label: row.name, value: row.key }))];
        this.buildSettingOptions();
      },
      error: () => this.messageService.add({ severity: 'warn', summary: 'שורות החישוב מההגדרות לא נטענו' })
    });
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  loadMenus(): void {
    this.loading = true;
    this.menuService.getMenuTemplates()
      .pipe(take(1))
      .subscribe({
        next: (menus) => {
          this.menus = menus;
          this.applyFilter();
          this.loading = false;
        },
        error: (err) => {
          this.messageService.add({
            severity: 'error',
            summary: 'שגיאה',
            detail: 'טעינת תפריטים נכשלה'
          });
          this.loading = false;
        }
      });
  }

  applyFilter(): void {
    let list = [...this.menus];
    if (this.searchTerm?.trim()) {
      const term = this.searchTerm.trim().toLowerCase();
      list = list.filter(m =>
        m.name.toLowerCase().includes(term) ||
        (m.description || '').toLowerCase().includes(term)
      );
    }
    this.filteredMenus = list;
  }

  setFilter(filter: string): void {
    this.selectedFilter = filter;
    this.applyFilter();
  }

  onSearch(): void {
    this.applyFilter();
  }

  // ===== CRUD =====

  openCreateForm(): void {
    this.menuForm = this.getEmptyForm();
    this.savedMenuName = '';
    this.menuFormMode = 'create';
    this.menuFormVisible = true;
    this.loadSettingOptions();
  }

  openEditForm(menu: MenuTemplate): void {
    this.menuFormMode = 'edit';
    this.savedMenuName = menu.name;
    this.menuForm = {
      id: menu.id,
      settingIds: { disposable: menu.disposable_setting_id ?? null, real: menu.real_setting_id ?? null, tray: menu.tray_setting_id ?? null },
      name: menu.name,
      description: menu.description || '',
      minGuests: menu.min_guests,
      basePricePerGuest: menu.base_price_per_guest ?? null,
      realDishesExtraPerGuest: menu.real_dishes_extra_per_guest ?? null,
      isTrayMenu: menu.is_tray_menu,
      settingSurcharge: menu.setting_surcharge ?? null,
      trayTablecloths: menu.tray_tablecloths ?? null,
      kosherType: menu.kosher_type || 'פרווה',
      calcProfile: menu.tablecloth_profile || ''
    };
    this.menuFormVisible = true;
    this.loadSettingOptions();
  }

  /** Read every time the dialog opens: the sets may have changed in Settings meanwhile. */
  private loadSettingOptions(): void {
    this.settingDrafts = {};
    if (!this.tools.length) this.toolService.getAllTools().pipe(take(1)).subscribe({ next: tools => this.tools = tools, error: () => undefined });
    this.tableSettingService.list().pipe(take(1)).subscribe({
      next: kinds => { this.settingKinds = kinds; this.buildSettingOptions(); },
      error: () => this.messageService.add({ severity: 'error', summary: 'לא ניתן לטעון את סוגי העריכה' })
    });
  }

  /** Again when the kind of menu changes: a sweet table or a Shabbat menu may have a default of its own. */
  buildSettingOptions(): void {
    for (const group of ['disposable', 'real', 'tray'] as TableSettingGroup[]) {
      this.settingOptions[group] = this.optionsOf(this.settingKinds.filter(k => k.group === group), this.defaultSetting(group));
    }
  }

  private defaultSetting(group: TableSettingGroup): TableSettingKind | undefined {
    const kinds = this.settingKinds.filter(k => k.group === group);
    const row = this.calcRows.find(r => r.key === this.menuForm.calcProfile) || this.calcRows.find(r => r.key === this.defaultCalcRow);
    return settingOfRow(kinds, group === 'tray' ? undefined : row);
  }

  private chosenSetting(group: TableSettingGroup): TableSettingKind | undefined {
    return this.settingKinds.find(k => k.id === this.menuForm.settingIds[group]) || this.defaultSetting(group);
  }

  settingContents(group: TableSettingGroup): string {
    const kind = this.chosenSetting(group);
    return kind ? setSummary(kind.items) || 'לא נבחרו כלים בסט הזה.' : '';
  }

  chooseSetting(group: TableSettingGroup, id: number | null): void {
    this.menuForm.settingIds[group] = id;
  }

  editSetting(group: TableSettingGroup): void {
    this.settingDrafts[group] = (this.chosenSetting(group)?.items || []).map(item => ({ ...item }));
  }

  cancelSettingEdit(group: TableSettingGroup): void {
    delete this.settingDrafts[group];
  }

  /** The set belongs to this menu alone, so it can be changed itself; any other set is copied. */
  private isOwnSetting(group: TableSettingGroup): boolean {
    const kind = this.settingKinds.find(k => k.id === this.menuForm.settingIds[group]);
    return !!kind && !!this.savedMenuName && !kind.is_default && !kind.default_profiles?.length
      && kind.menu_names.length === 1 && kind.menu_names[0] === this.savedMenuName;
  }

  draftNote(group: TableSettingGroup): string {
    return this.isOwnSetting(group) ? 'הסט הזה שייך רק לתפריט הזה. השינוי נשמר עם התפריט.'
      : 'בשמירת התפריט ייווצר סט חדש לתפריט הזה. שאר התפריטים לא משתנים.';
  }

  /** Saves the changed tools and makes the menu use them. */
  private saveSetting(group: TableSettingGroup): Observable<TableSettingKind> {
    const items = rowsToSave(this.settingDrafts[group]!);
    const id = this.menuForm.settingIds[group];
    const taken = new Set(this.settingKinds.filter(k => k.group === group).map(k => k.name));
    const base = this.menuForm.name.trim();
    let name = base;
    for (let number = 2; taken.has(name); number++) name = `${base} ${number}`;
    const call = this.isOwnSetting(group) ? this.tableSettingService.update(id!, { items }) : this.tableSettingService.create({ name, group, items });
    return call.pipe(take(1), tap(kind => {
      this.settingKinds = [...this.settingKinds.filter(k => k.id !== kind.id), kind];
      this.menuForm.settingIds[group] = kind.id;
      delete this.settingDrafts[group];
      this.buildSettingOptions();
    }));
  }

  private optionsOf(kinds: TableSettingKind[], main?: TableSettingKind): { label: string; value: number | null }[] {
    return [
      { label: `ברירת מחדל${main && !main.name.startsWith('ברירת מחדל') ? ` (${main.name})` : ''}`, value: null },
      ...kinds.filter(k => k !== main || kinds.length > 1).map(k => ({ label: k === main ? `תמיד "${k.name}"` : k.name, value: k.id }))
    ];
  }

  closeForm(): void {
    this.menuFormVisible = false;
    this.menuForm = this.getEmptyForm();
  }

  submitForm(): void {
    if (!this.isFormValid()) return;

    // The changed tools first; the menu then points at them. The server refuses a name that another menu has.
    const groups = (this.menuForm.isTrayMenu ? ['tray'] : ['disposable', 'real']) as TableSettingGroup[];
    this.menuFormSubmitting = true;
    from(groups.filter(group => this.settingDrafts[group])).pipe(concatMap(group => this.saveSetting(group)), toArray()).subscribe({
      next: () => this.sendMenu(),
      error: err => {
        this.menuFormSubmitting = false;
        this.messageService.add({ severity: 'error', summary: 'הכלים לסועד לא נשמרו', detail: apiErrorMessage(err, 'התפריט עוד לא נשמר') });
      },
    });
  }

  private sendMenu(): void {
    this.menuFormSubmitting = true;

    if (this.menuFormMode === 'create') {
      const payload: MenuTemplateCreate = {
        disposable_setting_id: this.menuForm.settingIds.disposable,
        real_setting_id: this.menuForm.settingIds.real,
        tray_setting_id: this.menuForm.settingIds.tray,
        name: this.menuForm.name,
        description: this.menuForm.description?.trim() || null,
        min_guests: this.menuForm.minGuests,
        base_price_per_guest: this.menuForm.basePricePerGuest ?? null,
        real_dishes_extra_per_guest: this.menuForm.realDishesExtraPerGuest ?? null,
        is_tray_menu: this.menuForm.isTrayMenu,
        setting_surcharge: this.menuForm.settingSurcharge,
        tray_tablecloths: this.menuForm.trayTablecloths,
        kosher_type: this.menuForm.kosherType,
        tablecloth_profile: this.menuForm.calcProfile
      };

      this.menuService.createMenuTemplate(payload)
        .pipe(take(1))
        .subscribe({
          next: (created) => {
            this.menus = [created, ...this.menus];
            this.applyFilter();
            this.messageService.add({
              severity: 'success',
              summary: 'תפריט נוצר',
              detail: `${created.name} נוסף בהצלחה`
            });
            this.menuFormSubmitting = false;
            this.closeForm();
          },
          error: (err) => {
            this.messageService.add({
              severity: 'error',
              summary: 'שגיאה',
              detail: apiErrorMessage(err, 'יצירת תפריט נכשלה')
            });
            this.menuFormSubmitting = false;
          }
        });
    } else if (this.menuForm.id) {
      const payload: MenuTemplateUpdate = {
        disposable_setting_id: this.menuForm.settingIds.disposable,
        real_setting_id: this.menuForm.settingIds.real,
        tray_setting_id: this.menuForm.settingIds.tray,
        name: this.menuForm.name,
        description: this.menuForm.description?.trim() || null,
        min_guests: this.menuForm.minGuests,
        base_price_per_guest: this.menuForm.basePricePerGuest ?? null,
        real_dishes_extra_per_guest: this.menuForm.realDishesExtraPerGuest ?? null,
        is_tray_menu: this.menuForm.isTrayMenu,
        setting_surcharge: this.menuForm.settingSurcharge,
        tray_tablecloths: this.menuForm.trayTablecloths,
        kosher_type: this.menuForm.kosherType,
        tablecloth_profile: this.menuForm.calcProfile
      };

      this.menuService.updateMenuTemplate(this.menuForm.id, payload)
        .pipe(take(1))
        .subscribe({
          next: (updated) => {
            const idx = this.menus.findIndex(m => m.id === updated.id);
            if (idx !== -1) this.menus[idx] = updated;
            this.applyFilter();
            this.messageService.add({
              severity: 'success',
              summary: 'תפריט עודכן',
              detail: `${updated.name} נשמר בהצלחה`
            });
            this.menuFormSubmitting = false;
            this.closeForm();
          },
          error: (err) => {
            this.messageService.add({
              severity: 'error',
              summary: 'שגיאה',
              detail: apiErrorMessage(err, 'עדכון תפריט נכשל')
            });
            this.menuFormSubmitting = false;
          }
        });
    }
  }

  deleteMenu(menu: MenuTemplate): void {
    this.confirmationService.confirm({
      message: `האם למחוק את התפריט "${menu.name}"?`,
      header: 'אישור מחיקה',
      icon: 'pi pi-trash',
      acceptLabel: 'מחק',
      rejectLabel: 'ביטול',
      acceptButtonStyleClass: 'p-button-danger',
      accept: () => {
        if (!menu.id) return;
        this.menuService.deleteMenuTemplate(menu.id)
          .pipe(take(1))
          .subscribe({
            next: () => {
              this.menus = this.menus.filter(m => m.id !== menu.id);
              this.applyFilter();
              this.messageService.add({
                severity: 'success',
                summary: 'תפריט נמחק',
                detail: `${menu.name} הוסר`
              });
            },
            error: (err) => {
              this.messageService.add({
                severity: 'error',
                summary: 'שגיאה',
                life: 9000,
                detail: typeof err?.error?.detail === 'string' ? err.error.detail : 'מחיקת תפריט נכשלה'
              });
            }
          });
      }
    });
  }

  openDetails(menu: MenuTemplate): void {
    // Reload the template fresh to get latest dishes data
    if (menu.id) {
      this.menuService.getMenuTemplate(menu.id)
        .pipe(take(1))
        .subscribe({
          next: (freshMenu) => {
            this.selectedMenu = freshMenu;
            this.detailVisible = true;
          },
          error: () => {
            this.selectedMenu = menu;
            this.detailVisible = true;
          }
        });
    } else {
      this.selectedMenu = menu;
      this.detailVisible = true;
    }
  }

  closeDetails(): void {
    this.detailVisible = false;
    this.selectedMenu = null;
  }

  // ===== Helpers =====

  isFormValid(): boolean {
    return !!(this.menuForm.name?.trim());
  }

  getCategoriesCount(menu: MenuTemplate): number {
    return (menu.categories?.length || 0) +
      (menu.sub_meals?.reduce((sum, sm) => sum + (sm.categories?.length || 0), 0) || 0);
  }

  /** Translate menu type from English to Hebrew */
  getMenuTypeHebrew(type: string): string {
    return type;
  }

  getMenuTypeSeverity(type: string): 'success' | 'info' | 'warn' | 'danger' | 'secondary' | 'contrast' {
    return 'info';
  }

  getKosherClass(type: string): string {
    switch (type) {
      case 'חלבי': return 'kosher-badge-dairy';
      case 'בשרי': return 'kosher-badge-meat';
      case 'פרווה': return 'kosher-badge-parve';
      default: return '';
    }
  }

  // ===== Dish Picker & Assignment =====

  openDishPicker(category: any): void {
    this.dishPickerCategory = category;
    this.dishPickerSearch = '';
    this.selectedPickerDishes = [];  // Reset selection
    // Load all dishes if not loaded
    if (this.allDishes.length === 0) {
      // The API caps a page at 200; load every page so the picker search covers the whole catalogue.
      const loadPage = (skip: number, acc: any[]) => this.dishService.getDishes({ is_active: true, limit: 200, skip })
        .pipe(take(1))
        .subscribe(response => {
          const items = [...acc, ...(response.items || [])];
          if ((response.items || []).length === 200 && items.length < (response.total || 0)) {
            loadPage(skip + 200, items);
            return;
          }
          this.allDishes = items;
          this.filterPickerDishes();
          this.dishPickerVisible = true;
        });
      loadPage(0, []);
    } else {
      this.filterPickerDishes();
      this.dishPickerVisible = true;
    }
  }

  toggleDishSelection(dish: any): void {
    const idx = this.selectedPickerDishes.findIndex(d => d.id === dish.id);
    if (idx >= 0) {
      this.selectedPickerDishes.splice(idx, 1);
    } else {
      this.selectedPickerDishes.push(dish);
    }
  }

  /** "בחר הכול": every dish that is shown now, also after a search. */
  get allPickerSelected(): boolean {
    return this.filteredPickerDishes.length > 0 && this.filteredPickerDishes.every(dish => this.isDishSelected(dish));
  }

  toggleAllPicker(): void {
    const shown = new Set(this.filteredPickerDishes.map(dish => dish.id));
    const rest = this.selectedPickerDishes.filter(dish => !shown.has(dish.id));
    this.selectedPickerDishes = this.allPickerSelected ? rest : [...rest, ...this.filteredPickerDishes];
  }

  /** What was set for this dish in the menu, in one short line; empty when nothing was. */
  dishAmounts(dish: any): string {
    return [
      this.isSweetMenu ? this.sweetAmountText(dish)
        : dish.units_per_guest != null ? `${dish.units_per_guest} יחידות לסועד` : '',
      this.selectedMenu?.is_tray_menu && dish.tray_quantity != null ? `${dish.tray_quantity} במגש` : '',
      this.selectedMenu?.is_tray_menu && dish.tray_price != null ? `₪${dish.tray_price} למגש` : '',
      this.selectedMenu?.is_tray_menu ? dish.tray_packaging || '' : '',
    ].filter(Boolean).join(' · ');
  }

  get isSweetMenu(): boolean {
    return this.selectedMenu?.calculation_kind === 'sweet' && !this.selectedMenu.is_tray_menu;
  }

  /** A sweet table is counted as "one unit for every X guests"; the menu keeps units per guest. 0 stays 0. */
  guestsPerUnit(units: number | null | undefined): number | null {
    return units == null ? null : units === 0 ? 0 : Math.round(10000 / units) / 10000;
  }

  unitsPerGuest(guests: number | null): number | null {
    return guests == null ? null : guests === 0 ? 0 : 1 / guests;
  }

  private sweetAmountText(dish: any): string {
    if (dish.units_per_guest == null) return '';
    const guests = this.guestsPerUnit(dish.units_per_guest);
    const partner = this.sweetDishes.find(other => other.id === dish.shares_with_id);
    return (guests === 0 ? 'הכמות מוזנת באירוע' : `יחידה לכל ${guests} סועדים`) + (partner ? `, מתחלק עם ${partner.dish_name}` : '');
  }

  private get sweetCategories(): any[] {
    return [...(this.selectedMenu?.categories ?? []), ...(this.selectedMenu?.sub_meals ?? []).flatMap(meal => meal.categories ?? [])];
  }

  private get sweetDishes(): any[] {
    return this.sweetCategories.flatMap(category => category.dish_mappings ?? []);
  }

  /** The dishes whose amount this one can share: they have an amount of their own. */
  shareOptions(dish: any): any[] {
    return this.sweetDishes.filter(other => other.id !== dish.id && other.units_per_guest != null
      && !this.sweetDishes.some(leader => leader.id === other.shares_with_id));
  }

  /** On a sweet table a dish without an amount comes out wrong. A category where no dish has one (the salads) is
      made by the bowl and is not marked, unless the whole menu has no amounts yet. */
  missingAmount(dish: any, category: any): boolean {
    if (!this.isSweetMenu || dish.units_per_guest != null || category.units_per_guest != null) return false;
    const counted = (cat: any) => (cat.dish_mappings ?? []).some((other: any) => other.units_per_guest != null);
    return counted(category) || !this.sweetCategories.some(cat => counted(cat) || cat.units_per_guest != null);
  }

  isDishSelected(dish: any): boolean {
    return this.selectedPickerDishes.some(d => d.id === dish.id);
  }

  addSelectedDishes(): void {
    if (!this.dishPickerCategory?.id || this.selectedPickerDishes.length === 0) return;

    this.dishPickerSubmitting = true;
    const categoryId = this.dishPickerCategory.id;
    let currentOrder = this.dishPickerCategory.dish_mappings?.length || 0;
    let completed = 0;
    let errors = 0;

    for (const dish of this.selectedPickerDishes) {
      const mapping: DishMenuMappingCreate = {
        dish_id: dish.id,
        category_id: categoryId,
        is_upgrade: false,
        display_order: currentOrder++
      };

      this.menuService.addDishToCategory(mapping)
        .pipe(take(1))
        .subscribe({
          next: (result) => {
            // Add to local array
            if (!this.dishPickerCategory.dish_mappings) this.dishPickerCategory.dish_mappings = [];
            this.dishPickerCategory.dish_mappings.push({
              id: result.id,
              mapping_id: result.id,
              dish_id: dish.id,
              dish_name: dish.name,
              dish_kosher_type: dish.kosher_type,
              dish_client_price: dish.client_price,
              is_upgrade: false,
              extra_charge: null,
              display_order: currentOrder - 1
            });
            completed++;
            this.checkSelectionComplete(completed, errors);
          },
          error: () => {
            errors++;
            completed++;
            this.checkSelectionComplete(completed, errors);
          }
        });
    }
  }

  private checkSelectionComplete(completed: number, errors: number): void {
    if (completed === this.selectedPickerDishes.length) {
      this.dishPickerSubmitting = false;
      this.filterPickerDishes();
      const successCount = completed - errors;
      if (successCount > 0) {
        this.messageService.add({
          severity: 'success',
          summary: 'מנות שויכו',
          detail: `${successCount} מנות נוספו ל${this.dishPickerCategory.name_hebrew}`
        });
      }
      if (errors > 0) {
        this.messageService.add({
          severity: 'warn',
          summary: 'שגיאה חלקית',
          detail: `${errors} מנות לא הצליחו להתווסף`
        });
      }
      this.selectedPickerDishes = [];
      this.dishPickerVisible = false;
    }
  }

  filterPickerDishes(): void {
    const existingDishIds = new Set(
      (this.dishPickerCategory?.dish_mappings || []).map((d: any) => d.dish_id)
    );
    let dishes = this.allDishes.filter(d => !existingDishIds.has(d.id));

    // Filter by menu's kosher type - exact match only
    // Default to 'פרווה' if not set
    const menuKosherType = this.selectedMenu?.kosher_type || 'פרווה';
    console.log('Menu kosher type:', menuKosherType, 'Selected menu:', this.selectedMenu);
    
    // Always filter by kosher type
    // Filter dishes based on menu's kosher type:
    // - Meat menu: show meat and parve dishes
    // - Dairy menu: show dairy and parve dishes
    // - Parve menu: show only parve dishes
    dishes = dishes.filter(d => {
      const dishKosher = d.kosher_type || 'פרווה';
      
      if (menuKosherType === 'בשרי') {
        return dishKosher === 'בשרי' || dishKosher === 'פרווה';
      } else if (menuKosherType === 'חלבי') {
        return dishKosher === 'חלבי' || dishKosher === 'פרווה';
      } else {
        // תפריט פרווה - רק מנות פרווה
        return dishKosher === 'פרווה';
      }
    });

    if (this.dishPickerSearch?.trim()) {
      const term = this.dishPickerSearch.trim().toLowerCase();
      dishes = dishes.filter(d =>
        d.name.toLowerCase().includes(term) ||
        (d.description || '').toLowerCase().includes(term)
      );
    }

    this.filteredPickerDishes = dishes;
  }

  addDishToCategory(dish: any): void {
    if (!this.dishPickerCategory?.id) return;

    const mapping: DishMenuMappingCreate = {
      dish_id: dish.id,
      category_id: this.dishPickerCategory.id,
      is_upgrade: false,
      display_order: (this.dishPickerCategory.dish_mappings?.length || 0)
    };

    this.menuService.addDishToCategory(mapping)
      .pipe(take(1))
      .subscribe({
        next: (result) => {
          // Add to local array
          if (!this.dishPickerCategory.dish_mappings) this.dishPickerCategory.dish_mappings = [];
          this.dishPickerCategory.dish_mappings.push({
            id: result.id,
            mapping_id: result.id,
            dish_id: dish.id,
            dish_name: dish.name,
            dish_kosher_type: dish.kosher_type,
            dish_client_price: dish.client_price,
            is_upgrade: false,
            extra_charge: null,
            display_order: (this.dishPickerCategory.dish_mappings?.length || 0)
          });
          this.filterPickerDishes(); // re-filter to remove added dish
          this.messageService.add({
            severity: 'success',
            summary: 'מנה שויכה',
            detail: `${dish.name} נוספה ל${this.dishPickerCategory.name_hebrew}`
          });
        },
        error: () => {
          this.messageService.add({
            severity: 'error',
            summary: 'שגיאה',
            detail: 'שיוך מנה נכשל'
          });
        }
      });
  }

  openDishEdit(dish: any): void {
    this.dishEditMap[dish.id] = {
      default_serving_mode: dish.default_serving_mode ?? null,
      is_upgrade: dish.is_upgrade ?? false,
      extra_charge: dish.extra_charge ?? null,
      units_per_guest: dish.units_per_guest ?? null,
      shares_with_id: this.sweetDishes.some(other => other.id === dish.shares_with_id) ? dish.shares_with_id : null,
      tray_quantity: dish.tray_quantity ?? null,
      tray_price: dish.tray_price ?? null,
      tray_cost: dish.tray_cost ?? null,
      tray_packaging: dish.tray_packaging ?? null
    };
  }

  cancelDishEdit(dish: any): void {
    delete this.dishEditMap[dish.id];
  }

  saveDishEdit(dish: any): void {
    const edit = this.dishEditMap[dish.id];
    if (!edit) return;
    const shared = this.sweetDishes.find(other => other.id === edit.shares_with_id);
    const amounts = { units_per_guest: shared ? shared.units_per_guest : edit.units_per_guest, shares_with_id: edit.shares_with_id, tray_quantity: edit.tray_quantity, tray_price: edit.tray_price,
      tray_cost: edit.tray_cost, tray_packaging: edit.tray_packaging?.trim() || null };
    this.menuService.updateDishMapping(dish.id, {
      default_serving_mode: edit.default_serving_mode,
      is_upgrade: edit.is_upgrade,
      extra_charge: edit.is_upgrade ? (edit.extra_charge ?? undefined) : undefined,
      ...amounts
    }).pipe(take(1)).subscribe({
      next: () => {
        dish.default_serving_mode = edit.default_serving_mode;
        dish.is_upgrade = edit.is_upgrade;
        dish.extra_charge = edit.is_upgrade ? edit.extra_charge : null;
        Object.assign(dish, amounts);
        for (const other of this.sweetDishes.filter(item => item.shares_with_id === dish.id)) {  // they follow this dish
          Object.assign(other, { units_per_guest: amounts.units_per_guest },
            amounts.shares_with_id ? { shares_with_id: amounts.shares_with_id } : amounts.units_per_guest == null ? { shares_with_id: null } : {});
        }
        delete this.dishEditMap[dish.id];
        this.messageService.add({ severity: 'success', summary: 'עודכן', detail: 'הגדרות מנה עודכנו' });
      },
      error: () => {
        this.messageService.add({ severity: 'error', summary: 'שגיאה', detail: 'עדכון מנה נכשל' });
      }
    });
  }

  removeDishFromCat(mappingId: number, category: any): void {
    this.confirmationService.confirm({
      message: 'האם להסיר את המנה מהקטגוריה?',
      header: 'אישור הסרה',
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'הסר',
      rejectLabel: 'ביטול',
      acceptButtonStyleClass: 'p-button-danger',
      accept: () => {
        this.menuService.removeDishFromCategory(mappingId)
          .pipe(take(1))
          .subscribe({
            next: () => {
              if (category.dish_mappings) {
                category.dish_mappings = category.dish_mappings.filter((d: any) => d.id !== mappingId);
              }
              const sharers = this.sweetDishes.filter(dish => dish.shares_with_id === mappingId);  // as the server hands the amount over
              sharers.sort((a, b) => a.id - b.id).forEach((dish, i) => dish.shares_with_id = i ? sharers[0].id : null);
              this.messageService.add({
                severity: 'success',
                summary: 'מנה הוסרה',
                detail: 'המנה הוסרה מהקטגוריה'
              });
            },
            error: () => {
              this.messageService.add({
                severity: 'error',
                summary: 'שגיאה',
                detail: 'הסרת מנה נכשלה'
              });
            }
          });
      }
    });
  }

  deleteCategory(category: MenuCategory, subMeal?: any): void {
    const dishCount = category.dish_mappings?.length || 0;
    const warningMessage = dishCount > 0
      ? `האם למחוק את הקטגוריה "${category.name_hebrew}"? יש בה ${dishCount} מנות משויכות שיוסרו גם כן.`
      : `האם למחוק את הקטגוריה "${category.name_hebrew}"?`;

    this.confirmationService.confirm({
      message: warningMessage,
      header: 'אישור מחיקת קטגוריה',
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'מחק',
      rejectLabel: 'ביטול',
      acceptButtonStyleClass: 'p-button-danger',
      accept: () => {
        if (!category.id) return;

        this.menuService.deleteCategory(category.id)
          .pipe(take(1))
          .subscribe({
            next: () => {
              // Remove from sub-meal categories
              if (subMeal && subMeal.categories) {
                subMeal.categories = subMeal.categories.filter((c: MenuCategory) => c.id !== category.id);
              }
              // Remove from direct categories
              if (this.selectedMenu?.categories) {
                this.selectedMenu.categories = this.selectedMenu.categories.filter(c => c.id !== category.id);
              }
              this.messageService.add({
                severity: 'success',
                summary: 'קטגוריה נמחקה',
                detail: `הקטגוריה "${category.name_hebrew}" נמחקה בהצלחה`
              });
            },
            error: (err) => {
              this.messageService.add({
                severity: 'error',
                summary: 'שגיאה',
                life: 9000,
                detail: typeof err?.error?.detail === 'string' ? err.error.detail : 'מחיקת קטגוריה נכשלה'
              });
            }
          });
      }
    });
  }

  private getEmptyForm(): MenuFormModel {
    return {
      settingIds: { disposable: null, real: null, tray: null },
      name: '',
      description: '',
      minGuests: 0,
      basePricePerGuest: null,
      realDishesExtraPerGuest: null,
      isTrayMenu: false,
      settingSurcharge: null,
      trayTablecloths: null,
      kosherType: 'פרווה',
      calcProfile: ''
    };
  }

  // ── Sub-Meal Form Methods ──────────────────────────────────────────

  openSubMealForm(): void {
    this.subMealForm = {
      name: '',
      displayOrder: (this.selectedMenu?.sub_meals?.length || 0),
      isSplittable: false,
      splitExtraCharge: null
    };
    this.subMealFormVisible = true;
  }

  closeSubMealForm(): void {
    this.subMealFormVisible = false;
  }

  submitSubMealForm(): void {
    if (!this.selectedMenu?.id || !this.subMealForm.name?.trim()) return;

    this.subMealFormSubmitting = true;
    const payload = {
      template_id: this.selectedMenu.id,
      name: this.subMealForm.name,
      display_order: this.subMealForm.displayOrder,
      is_splittable: this.subMealForm.isSplittable,
      split_extra_charge: this.subMealForm.splitExtraCharge
    };
    const menuId = this.selectedMenu.id;

    this.menuService.createSubMeal(payload)
      .pipe(take(1))
      .subscribe({
        next: (created) => {
          // Refresh the menu detail
          this.loadMenuDetail(menuId);
          this.messageService.add({
            severity: 'success',
            summary: 'סעודה נוספה',
            detail: `${created.name} נוספה בהצלחה`
          });
          this.subMealFormSubmitting = false;
          this.closeSubMealForm();
        },
        error: (err) => {
          this.messageService.add({
            severity: 'error',
            summary: 'שגיאה',
            detail: apiErrorMessage(err, 'הוספת סעודה נכשלה')
          });
          this.subMealFormSubmitting = false;
        }
      });
  }

  // ── Category Form Methods ──────────────────────────────────────────

  private prepareSubMealOptions(): void {
    this.subMealsForSelect = (this.selectedMenu?.sub_meals || [])
      .filter(sm => sm.id !== undefined)
      .map(sm => ({
        label: sm.name,
        value: sm.id as number
      }));
  }

  openCategoryForm(subMealId?: number): void {
    this.prepareSubMealOptions();
    this.editingCategoryId = null;
    this.categoryForm = {
      nameHebrew: '',
      subMealId: subMealId || null,
      quota: null,
      displayOrder: 0,
      trayQuantity: null,
      trayPrice: null,
      trayCost: null,
      unitsPerGuest: null
    };
    this.categoryFormVisible = true;
  }

  openCategoryEdit(category: MenuCategory, subMealId?: number): void {
    if (!category.id) return;
    this.prepareSubMealOptions();
    this.editingCategoryId = category.id;
    this.categoryForm = {
      nameHebrew: category.name_hebrew || '',
      subMealId: subMealId ?? category.sub_meal_id ?? null,
      quota: category.quota ?? null,
      displayOrder: category.display_order ?? 0,
      trayQuantity: category.tray_quantity ?? null,
      trayPrice: category.tray_price ?? null,
      trayCost: category.tray_cost ?? null,
      unitsPerGuest: category.units_per_guest ?? null
    };
    this.categoryFormVisible = true;
  }

  closeCategoryForm(): void {
    this.categoryFormVisible = false;
    this.editingCategoryId = null;
  }

  submitCategoryForm(): void {
    if (!this.selectedMenu?.id || !this.categoryForm.nameHebrew?.trim()) return;

    this.categoryFormSubmitting = true;
    const menuId = this.selectedMenu.id;
    const nameHebrew = this.categoryForm.nameHebrew.trim();
    const common: any = {
      template_id: this.categoryForm.subMealId ? null : menuId,
      sub_meal_id: this.categoryForm.subMealId || null,
      name_hebrew: nameHebrew,
      display_order: this.categoryForm.displayOrder ?? 0,
      quota: this.categoryForm.quota ?? null,
      units_per_guest: this.categoryForm.unitsPerGuest ?? null
    };
    if (this.selectedMenu.is_tray_menu) {
      // Tray menus are priced and costed per tray (user 2026-12-07).
      common.tray_quantity = this.categoryForm.trayQuantity ?? null;
      common.tray_price = this.categoryForm.trayPrice ?? null;
      common.tray_cost = this.categoryForm.trayCost ?? null;
    }

    const isEdit = this.editingCategoryId !== null;
    const request$ = isEdit
      ? this.menuService.updateCategory(this.editingCategoryId!, common)
      // Internal key is generated from the Hebrew name; the user never types it.
      : this.menuService.createCategory({ ...common, name: nameHebrew.replace(/\s+/g, '_'), is_required: true });

    request$
      .pipe(take(1))
      .subscribe({
        next: (saved) => {
          this.loadMenuDetail(menuId);
          this.messageService.add({
            severity: 'success',
            summary: isEdit ? 'קטגוריה עודכנה' : 'קטגוריה נוספה',
            detail: `${saved.name_hebrew} ${isEdit ? 'עודכנה' : 'נוספה'} בהצלחה`
          });
          this.categoryFormSubmitting = false;
          this.closeCategoryForm();
        },
        error: (err) => {
          this.messageService.add({
            severity: 'error',
            summary: 'שגיאה',
            detail: apiErrorMessage(err, isEdit ? 'עדכון קטגוריה נכשל' : 'הוספת קטגוריה נכשלה')
          });
          this.categoryFormSubmitting = false;
        }
      });
  }

  private loadMenuDetail(menuId: number): void {
    this.menuService.getMenuTemplate(menuId)
      .pipe(take(1))
      .subscribe({
        next: (menu) => {
          this.selectedMenu = menu;
          // Also update in the list
          const idx = this.menus.findIndex(m => m.id === menu.id);
          if (idx !== -1) this.menus[idx] = menu;
        }
      });
  }
}
