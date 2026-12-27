import { Component, OnDestroy, OnInit, ChangeDetectionStrategy, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Observable, Subject, firstValueFrom, from } from 'rxjs';
import { take, takeUntil } from 'rxjs/operators';
import { ButtonModule } from 'primeng/button';
import { CardModule } from 'primeng/card';
import { InputTextModule } from 'primeng/inputtext';
import { InputNumberModule } from 'primeng/inputnumber';
import { SelectModule } from 'primeng/select';
import { CheckboxModule } from 'primeng/checkbox';
import { DividerModule } from 'primeng/divider';
import { ToastModule } from 'primeng/toast';
import { MessageService } from 'primeng/api';
import { FloatLabelModule } from 'primeng/floatlabel';
import { FieldsetModule } from 'primeng/fieldset';
import { ToggleButtonModule } from 'primeng/togglebutton';
import { MultiSelectModule } from 'primeng/multiselect';
import { TooltipModule } from 'primeng/tooltip';
import { TagModule } from 'primeng/tag';
import {
  DashboardWidgetConfig,
  DashboardWidgetGroup,
  LookupData,
  LookupListKey
} from '../../core/constants/app.constants';
import { LookupService } from '../../core/services/lookup.service';
import { ThemeService, Theme } from '../../core/services/theme.service';
import { UnitConversionService, UnitConversionCreate } from '../../core/services/unit-conversion.service';
import { UnitConversion } from '../../core/models';
import { ApiMenuService } from '../../services/api-menu.service';
import { ApiLookupService } from '../../services/api-lookup.service';
import { ApiEventService } from '../../services/api-event.service';
import { ApiSaveCheckService } from '../../services/api-save-check.service';
import { apiErrorMessage } from '../../core/utils/api-error.util';
import { ApiServingTemplateService } from '../../services/api-serving-template.service';
import { DriverTextSection, StockTiming } from '../../core/models/api.models';
import { InstructionTextComponent } from '../../shared/instruction-text/instruction-text.component';
import { RouterLink } from '@angular/router';
import { DessertSettingsComponent } from '../../shared/dessert-settings/dessert-settings.component';

interface AppSettings {
  general: {
    appName: string;
    defaultParticipants: number;
    currency: string;
    language: string;
    theme: string;
  };
  dishes: {
    defaultServingSize: number;
    showPricesInCards: boolean;
    autoSaveChanges: boolean;
    defaultCategory: string;
    defaultKosherType: string;
    showIngredientsCount: boolean;
  };
  events: {
    autoSelectCurrentEvent: boolean;
    showEventInfoInHeader: boolean;
    defaultMenuType: string;
    maxEventsHistory: number;
  };
  products: {
    defaultView: 'table';
    autoUpdatePrices: boolean;
    showSupplierInfo: boolean;
    lowStockThreshold: number;
    defaultCategory: string;
  };
  advanced: {
    enableLogging: boolean;
    autoBackup: boolean;
    backupInterval: number; // in days
    clearDataOnExit: boolean;
  };
}

@Component({
  selector: 'app-settings',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    ButtonModule,
    CardModule,
    InputTextModule,
    InputNumberModule,
    SelectModule,
    CheckboxModule,
    DividerModule,
    ToastModule,
    FloatLabelModule,
    FieldsetModule,
    ToggleButtonModule,
    MultiSelectModule,
    TagModule,
    TooltipModule,
    InstructionTextComponent, RouterLink, DessertSettingsComponent
  ],
  templateUrl: './settings.html',
  styleUrls: ['./settings.scss'],
  providers: [MessageService],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class SettingsComponent implements OnInit, OnDestroy {
  private readonly destroy$ = new Subject<void>();

  settings: AppSettings;
  lookupData: LookupData | null = null;
  currentTheme: Theme = 'light';
  isDarkMode = false;

  // Unit Conversions
  unitConversions: UnitConversion[] = [];
  loadingConversions = false;
  private retryLoadConversions = 0;
  private readonly maxRetries = 3;
  measurementUnitsOptions: { label: string; value: string }[] = [];
  newConversion: UnitConversionCreate = {
    fromUnit: '',
    toUnit: '',
    factor: 1,
    description: ''
  };

  readonly currencyOptions = [
    { label: 'שקל חדש (₪)', value: 'ILS' },
    { label: 'דולר ($)', value: 'USD' },
    { label: 'יורו (€)', value: 'EUR' }
  ];

  readonly languageOptions = [
    { label: 'עברית', value: 'he' },
    { label: 'English', value: 'en' }
  ];

  readonly themeOptions = [
    { label: 'בהיר - כחול', value: 'lara-light-blue' },
    { label: 'בהיר - ירוק', value: 'lara-light-green' },
    { label: 'כהה - כחול', value: 'lara-dark-blue' },
    { label: 'כהה - ירוק', value: 'lara-dark-green' }
  ];

  dishCategories: { label: string; value: string }[] = [];
  kosherTypes: { label: string; value: string }[] = [];
  // menuTypes removed: now loaded from menu templates API
  menuTypes: { label: string; value: string }[] = [];
  productCategories: { label: string; value: string }[] = [];
  eventCategories: string[] = [];
  newEventCategory = '';
  loadingEventCategories = false;
  // Dish yield containers (גסטרונום / מגש...) — backend lookup "dish_yield_units"
  dishYieldUnits: string[] = [];
  newDishYieldUnit = '';

  readonly listKeys: LookupListKey[] = [
    'kosherTypes',
    'measurementUnits',
    'productCategories',
    'inventoryStatuses',
    'eventStatuses',
    'toolCategories',
    'toolSubCategories'
  ];

  listDrafts: Record<LookupListKey, string> = {
    kosherTypes: '',
    measurementUnits: '',
    productCategories: '',
    inventoryStatuses: '',
    eventStatuses: '',
    toolCategories: '',
    toolSubCategories: ''
  };

  editableLists: Record<LookupListKey, string[]> = {
    kosherTypes: [],
    measurementUnits: [],
    productCategories: [],
    inventoryStatuses: [],
    eventStatuses: [],
    toolCategories: [],
    toolSubCategories: []
  };

  listGroups = [
    {
      title: 'ניהול מנות',
      description: 'בנה קטגוריות, סוגי כשרות ויחידות מידה מותאמות לתהליך ההכנה.',
      lists: [
        {
          key: 'dishCategories' as LookupListKey,
          label: 'קטגוריות מנות',
          placeholder: 'הוסף קטגוריה חדשה',
          icon: 'pi pi-th-large'
        },
        {
          key: 'kosherTypes' as LookupListKey,
          label: 'סוגי כשרות',
          placeholder: 'הוסף סוג כשרות',
          icon: 'pi pi-shield'
        },
        {
          key: 'measurementUnits' as LookupListKey,
          label: 'יחידות מידה',
          placeholder: 'הוסף יחידת מידה',
          icon: 'pi pi-compass'
        }
      ]
    },
    {
      title: 'ניהול מוצרים',
      description: 'התאם את קטגוריות המלאי וסוגי הסטטוסים לצוות הרכש שלך.',
      lists: [
        {
          key: 'productCategories' as LookupListKey,
          label: 'קטגוריות מוצרים',
          placeholder: 'הוסף קטגוריה חדשה',
          icon: 'pi pi-box'
        },
        {
          key: 'inventoryStatuses' as LookupListKey,
          label: 'סטטוס מלאי',
          placeholder: 'הוסף סטטוס מלאי',
          icon: 'pi pi-chart-line'
        }
      ]
    },
    {
      title: 'ניהול כלים',
      description: 'התאם קטגוריות כלים וסוגים (חד"פ / אמיתי) לניהול הציוד שלך.',
      lists: [
        {
          key: 'toolCategories' as LookupListKey,
          label: 'קטגוריות כלים',
          placeholder: 'הוסף קטגוריה חדשה',
          icon: 'pi pi-th-large'
        },
        {
          key: 'toolSubCategories' as LookupListKey,
          label: 'תת קטגוריות כלים',
          placeholder: 'הוסף תת קטגוריה',
          icon: 'pi pi-tags'
        }
      ]
    },
    {
      title: 'ניהול לוח בקרה',
      description: 'קבע אילו סוגי תפריטים ותובנות מזינים את הוויזואליזציות בלוח הבקרה.',
      lists: [
        {
          key: 'menuTypes' as LookupListKey,
          label: 'סוגי תפריטים',
          placeholder: 'הוסף סוג תפריט',
          icon: 'pi pi-book'
        },
        {
          key: 'eventStatuses' as LookupListKey,
          label: 'סטטוסי אירוע',
          placeholder: 'הוסף סטטוס אירוע',
          icon: 'pi pi-calendar'
        }
      ]
    }
  ];

  dashboardCollections: Record<DashboardWidgetGroup, DashboardWidgetConfig[]> = {
    dashboardSections: [],
    dashboardMetrics: []
  };

  dashboardDrafts: Record<DashboardWidgetGroup, { label: string; description: string }> = {
    dashboardSections: { label: '', description: '' },
    dashboardMetrics: { label: '', description: '' }
  };

  dashboardGroups = [
    {
      key: 'dashboardSections' as DashboardWidgetGroup,
      title: 'כרטיסי על בלוח הבקרה',
      description: 'בחר אילו כרטיסי מידע מוצגים כשמשתמש נכנס ללוח הבקרה.',
      addPlaceholder: 'שם אזור חדש',
      addDescriptionPlaceholder: 'תיאור קצר לאזור'
    },
    {
      key: 'dashboardMetrics' as DashboardWidgetGroup,
      title: 'מדדי עומק וניתוחים',
      description: 'נהל מדדי ביצועים משלימים והתראות חכמות ללוח הבקרה.',
      addPlaceholder: 'שם מדד חדש',
      addDescriptionPlaceholder: 'מה מודד המדד הזה?'
    }
  ];

  constructor(
    private messageService: MessageService,
    private lookupService: LookupService,
    private themeService: ThemeService,
    private unitConversionService: UnitConversionService,
    private menuService: ApiMenuService,
    private apiLookupService: ApiLookupService,
    private apiEventService: ApiEventService,
    private servingTemplateService: ApiServingTemplateService,
    private cdr: ChangeDetectorRef,
    private saveCheckService: ApiSaveCheckService
  ) {
    this.settings = this.buildDefaultSettings();
    this.currentTheme = this.themeService.getCurrentTheme();
    this.isDarkMode = this.currentTheme === 'dark';
  }

  restoringKits = false;

  /** Item 14 (user 2026-12-10): when an approved event takes its stock. */
  stockTiming: StockTiming = { mode: 'next_day', hours: 0 };
  savedStockTiming: StockTiming = { ...this.stockTiming };
  savingStockTiming = false;
  readonly stockTimingOptions: { label: string; value: StockTiming['mode'] }[] = [
    { label: 'לפני תחילת האירוע', value: 'before' },
    { label: 'בשעת תחילת האירוע (מיד)', value: 'at' },
    { label: 'אחרי תחילת האירוע', value: 'after' },
    { label: 'ביום שאחרי האירוע', value: 'next_day' },
  ];

  private loadStockTiming(): void {
    this.apiEventService.getStockTiming().pipe(takeUntil(this.destroy$)).subscribe({
      next: timing => { this.applyStockTiming(timing); this.cdr.markForCheck(); },
      error: () => this.notify('error', 'שגיאה', 'לא ניתן לטעון את מועד הורדת המלאי.'),
    });
  }

  private applyStockTiming(timing: StockTiming): void {
    this.savedStockTiming = timing;
    this.stockTiming = { ...timing };
  }

  /** The hours count only before or after the start. */
  get stockTimingChanged(): boolean {
    const { mode, hours } = this.stockTiming;
    return mode !== this.savedStockTiming.mode
      || ((mode === 'before' || mode === 'after') && (hours || 0) !== (this.savedStockTiming.hours || 0));
  }

  cancelStockTiming(): void {
    this.applyStockTiming(this.savedStockTiming);
  }

  /** Enter in a field that is saved on leaving it. */
  blurField(event: globalThis.Event): void {
    (event.target as HTMLElement).blur();
  }

  /** Lists are changed by row number, so changes run one after the other: leaving an edited row by
   *  clicking its trash button saves first and deletes after. */
  private listChange: Promise<unknown> = Promise.resolve();

  private changeList<T>(call: () => Observable<T>): Observable<T> {
    const result = this.listChange.then(() => firstValueFrom(call()));
    this.listChange = result.catch(() => undefined);
    return from(result);
  }

  /** Item 9: above this many guests an event shows a warning. */
  guestWarningLimit: number | null = null;
  private savedGuestWarning: number | null = null;

  private loadGuestWarning(): void {
    this.apiEventService.getGuestWarning().pipe(takeUntil(this.destroy$)).subscribe({
      next: ({ limit }) => { this.guestWarningLimit = this.savedGuestWarning = limit; this.cdr.markForCheck(); },
      error: () => this.notify('error', 'שגיאה', 'לא ניתן לטעון את סף האורחים.'),
    });
  }

  saveGuestWarning(): void {
    if (!this.guestWarningLimit) this.guestWarningLimit = this.savedGuestWarning; // an empty field goes back
    if (!this.guestWarningLimit || this.guestWarningLimit === this.savedGuestWarning) return;
    this.apiEventService.setGuestWarning(this.guestWarningLimit).pipe(takeUntil(this.destroy$)).subscribe({
      next: ({ limit }) => {
        this.guestWarningLimit = this.savedGuestWarning = limit;
        this.notify('success', 'נשמר', `אזהרה תופיע מעל ${limit} אורחים.`);
        this.cdr.markForCheck();
      },
      error: err => this.notify('error', 'שגיאה', typeof err?.error?.detail === 'string' ? err.error.detail : 'לא ניתן לשמור.'),
    });
  }

  /** Item 38: above this quantity in stock a save asks first. */
  stockWarningLimit: number | null = null;
  private savedStockWarning: number | null = null;

  private loadStockWarning(): void {
    this.saveCheckService.getStockWarning().pipe(takeUntil(this.destroy$)).subscribe({
      next: ({ limit }) => { this.stockWarningLimit = this.savedStockWarning = limit; this.cdr.markForCheck(); },
      error: () => this.notify('error', 'שגיאה', 'לא ניתן לטעון את סף המלאי.'),
    });
  }

  saveStockWarning(): void {
    if (!this.stockWarningLimit) this.stockWarningLimit = this.savedStockWarning; // an empty field goes back
    if (!this.stockWarningLimit || this.stockWarningLimit === this.savedStockWarning) return;
    this.saveCheckService.setStockWarning(this.stockWarningLimit).pipe(takeUntil(this.destroy$)).subscribe({
      next: ({ limit }) => {
        this.stockWarningLimit = this.savedStockWarning = limit;
        this.notify('success', 'נשמר', `אזהרה תופיע מעל כמות של ${limit.toLocaleString('he-IL')}.`);
        this.cdr.markForCheck();
      },
      error: err => this.notify('error', 'שגיאה', apiErrorMessage(err, 'לא ניתן לשמור.')),
    });
  }

  saveStockTiming(): void {
    this.savingStockTiming = true;
    this.apiEventService.setStockTiming({ mode: this.stockTiming.mode, hours: this.stockTiming.hours || 0 })
      .pipe(takeUntil(this.destroy$)).subscribe({
        next: timing => {
          this.savingStockTiming = false;
          this.applyStockTiming(timing);
          this.notify('success', 'נשמר', timing.description || 'מועד הורדת המלאי נשמר.');
          this.cdr.markForCheck();
        },
        error: (err) => {
          this.savingStockTiming = false;
          this.notify('error', 'שגיאה', err?.error?.detail || 'לא ניתן לשמור.');
          this.cdr.markForCheck();
        },
      });
  }

  /** Settings → serving kits, advanced (user 2026-12-09): add the business's basic kits that are missing. */
  restoreBasicKits(): void {
    this.restoringKits = true;
    this.servingTemplateService.importWorkbook().pipe(takeUntil(this.destroy$)).subscribe({
      next: stats => {
        this.restoringKits = false;
        this.notify('success', 'הערכות הושלמו', stats.templates_created
          ? `נוספו ${stats.templates_created} ערכות${stats.tools_created ? `, ונוספו ${stats.tools_created} כלים למלאי (כמות 0)` : ''}.`
          : 'כל הערכות הבסיסיות כבר קיימות.');
        this.cdr.markForCheck();
      },
      error: () => { this.restoringKits = false; this.notify('error', 'שגיאה', 'לא ניתן להשלים את הערכות.'); this.cdr.markForCheck(); },
    });
  }

  ngOnInit(): void {
    this.loadStockTiming();
    this.loadGuestWarning();
    this.loadStockWarning();
    this.lookupService.lookup$
      .pipe(takeUntil(this.destroy$))
      .subscribe(data => {
        this.lookupData = data;
        this.updateSelectOptions(data);
        this.listKeys.forEach(key => {
          this.editableLists[key] = [...data[key]];
        });
        this.dashboardCollections.dashboardSections = data.dashboardSections.map(widget => ({ ...widget }));
        this.dashboardCollections.dashboardMetrics = data.dashboardMetrics.map(widget => ({ ...widget }));
        this.syncSettingsWithLookups(data);
        
        // Update measurement units options for conversion dropdowns
        this.measurementUnitsOptions = data.measurementUnits.map(u => ({ label: u, value: u }));
      });

    this.themeService.theme$
      .pipe(takeUntil(this.destroy$))
      .subscribe(theme => {
        this.currentTheme = theme;
        this.isDarkMode = theme === 'dark';
      });

    this.loadSettings();
    this.loadUnitConversions();
    this.loadMenuTypes();
    this.loadEventCategories();
  }

  /** Return sheet fixed item rows (backend lookup driver_return_fixed). */
  readonly driverSections = [
    { key: 'driver_return_fixed', title: 'פריטים קבועים בטבלת דף החזור', sheet: 'דף מוביל חזור' },
  ];
  /** Driver sheet instruction text (rich text), default for every event (user 2026-11-30). */
  driverTextSections: DriverTextSection[] = [];
  driverTextDrafts: Record<string, string> = {};

  loadDriverTextSections(): void {
    this.apiEventService.getDriverTexts().pipe(take(1)).subscribe({
      next: sections => { this.applyDriverTextSections(sections); },
      error: () => this.notify('error', 'שגיאה', 'לא ניתן לטעון את הוראות המוביל.')
    });
  }

  private applyDriverTextSections(sections: DriverTextSection[]): void {
    this.driverTextSections = sections;
    this.driverTextDrafts = Object.fromEntries(sections.map(section => [section.key, section.html]));
    this.cdr.markForCheck();
  }

  isDriverTextDirty(section: DriverTextSection): boolean {
    return (this.driverTextDrafts[section.key] ?? section.html) !== section.html;
  }

  saveDriverTextSection(section: DriverTextSection): void {
    this.apiEventService.saveDriverText(section.key, this.driverTextDrafts[section.key] ?? '').pipe(take(1)).subscribe({
      next: sections => { this.applyDriverTextSections(sections); this.notify('success', 'נשמר', `"${section.title}" עודכן לכל האירועים.`); },
      error: () => this.notify('error', 'שגיאה', 'לא ניתן לשמור.')
    });
  }

  resetDriverTextSection(section: DriverTextSection): void {
    this.apiEventService.resetDriverText(section.key).pipe(take(1)).subscribe({
      next: sections => { this.applyDriverTextSections(sections); this.notify('success', 'שוחזר', `"${section.title}" חזר לנוסח המקורי.`); },
      error: () => this.notify('error', 'שגיאה', 'לא ניתן לשחזר.')
    });
  }

  driverTexts: Record<string, string[]> = {};
  newDriverLine: Record<string, string> = {};

  private applyDriverTexts(data: Record<string, string[] | undefined>): void {
    for (const section of this.driverSections) {
      this.driverTexts[section.key] = [...(data[section.key] || [])];
    }
  }

  private reloadDriverTexts(): void {
    this.apiLookupService.getAllLookupData().pipe(take(1)).subscribe({
      next: data => { this.applyDriverTexts(data); this.cdr.markForCheck(); }
    });
  }

  addDriverLine(key: string): void {
    const value = (this.newDriverLine[key] || '').trim();
    if (!value) return;
    this.changeList(() => this.apiLookupService.addLookupValue(key, value)).subscribe({
      next: () => { this.newDriverLine[key] = ''; this.reloadDriverTexts(); },
      error: () => this.notify('error', 'שגיאה', 'לא ניתן להוסיף (אולי השורה כבר קיימת).')
    });
  }

  updateDriverLine(key: string, index: number): void {
    const value = (this.driverTexts[key]?.[index] || '').trim();
    if (!value) { this.reloadDriverTexts(); return; }
    this.changeList(() => this.apiLookupService.updateLookupValue(key, index, value)).subscribe({
      next: () => this.notify('success', 'נשמר', 'השורה עודכנה.'),
      error: () => { this.notify('error', 'שגיאה', 'לא ניתן לעדכן.'); this.reloadDriverTexts(); }
    });
  }

  deleteDriverLine(key: string, index: number): void {
    this.changeList(() => this.apiLookupService.deleteLookupValue(key, index)).subscribe({
      next: () => this.reloadDriverTexts(),
      error: () => this.notify('error', 'שגיאה', 'לא ניתן להסיר.')
    });
  }

  private reloadDishYieldUnits(): void {
    this.apiLookupService.getAllLookupData().pipe(take(1)).subscribe({
      next: data => {
        this.dishYieldUnits = [...(data.dish_yield_units || [])];
        this.cdr.markForCheck();
      }
    });
  }

  addDishYieldUnit(): void {
    const value = this.newDishYieldUnit.trim();
    if (!value || this.dishYieldUnits.includes(value)) return;
    this.changeList(() => this.apiLookupService.addLookupValue('dish_yield_units', value)).subscribe({
      next: () => { this.newDishYieldUnit = ''; this.reloadDishYieldUnits(); },
      error: () => this.notify('error', 'שגיאה', 'לא ניתן להוסיף את יחידת התפוקה.')
    });
  }

  updateDishYieldUnit(index: number): void {
    const value = (this.dishYieldUnits[index] || '').trim();
    if (!value) { this.reloadDishYieldUnits(); return; }
    this.changeList(() => this.apiLookupService.updateLookupValue('dish_yield_units', index, value)).subscribe({
      next: () => this.notify('success', 'נשמר', 'יחידת התפוקה עודכנה.'),
      error: () => { this.notify('error', 'שגיאה', 'לא ניתן לעדכן.'); this.reloadDishYieldUnits(); }
    });
  }

  deleteDishYieldUnit(index: number): void {
    this.changeList(() => this.apiLookupService.deleteLookupValue('dish_yield_units', index)).subscribe({
      next: () => this.reloadDishYieldUnits(),
      error: () => this.notify('error', 'שגיאה', 'לא ניתן להסיר.')
    });
  }

  loadEventCategories(): void {
    this.loadingEventCategories = true;
    this.apiLookupService.getAllLookupData().pipe(take(1)).subscribe({
      next: data => {
        this.eventCategories = [...(data.event_categories || [])];
        this.dishYieldUnits = [...(data.dish_yield_units || [])];
        this.applyDriverTexts(data);
        this.loadDriverTextSections();
        this.loadingEventCategories = false;
        this.cdr.markForCheck();
      },
      error: () => {
        this.loadingEventCategories = false;
        this.notify('error', 'שגיאה', 'לא ניתן לטעון את קטגוריות האירועים.');
        this.cdr.markForCheck();
      }
    });
  }

  /** Only this list, so text being edited in the other cards stays. */
  private reloadEventCategories(): void {
    this.apiLookupService.getAllLookupData().pipe(take(1)).subscribe({
      next: data => { this.eventCategories = [...(data.event_categories || [])]; this.cdr.markForCheck(); }
    });
  }

  addEventCategory(): void {
    const value = this.newEventCategory.trim();
    if (!value || this.eventCategories.includes(value)) {
      return;
    }
    this.changeList(() => this.apiLookupService.addLookupValue('event_categories', value)).subscribe({
      next: () => {
        this.newEventCategory = '';
        this.notify('success', 'נוסף בהצלחה', 'קטגוריית האירוע נוספה.');
        this.reloadEventCategories();
      },
      error: () => this.notify('error', 'שגיאה', 'לא ניתן להוסיף את הקטגוריה.')
    });
  }

  updateEventCategory(index: number): void {
    const value = (this.eventCategories[index] || '').trim();
    if (!value) {
      this.reloadEventCategories();
      return;
    }
    this.changeList(() => this.apiLookupService.updateLookupValue('event_categories', index, value)).subscribe({
      next: () => {
        this.notify('success', 'נשמר', 'קטגוריית האירוע עודכנה.');
      },
      error: () => {
        this.notify('error', 'שגיאה', 'לא ניתן לעדכן את הקטגוריה.');
        this.reloadEventCategories();
      }
    });
  }

  deleteEventCategory(index: number): void {
    this.changeList(() => this.apiLookupService.deleteLookupValue('event_categories', index)).subscribe({
      next: () => {
        this.notify('info', 'הקטגוריה הוסרה', 'אירועים קיימים נשארו ללא שינוי.');
        this.reloadEventCategories();
      },
      error: () => this.notify('error', 'שגיאה', 'לא ניתן להסיר את הקטגוריה.')
    });
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  loadSettings(): void {
    const savedSettings = localStorage.getItem('appSettings');
    if (savedSettings) {
      try {
        const parsed = JSON.parse(savedSettings);
        this.settings = { ...this.settings, ...parsed };
        if (this.lookupData) {
          this.syncSettingsWithLookups(this.lookupData);
        }
      } catch (error) {
        console.error('Error loading settings:', error);
        this.notify('warn', 'שגיאה', 'לא ניתן לטעון הגדרות קודמות, נטענות ברירות מחדל.');
      }
    }
  }

  resetAllLookupData(): void {
    this.lookupService.resetAll();
    this.notify('info', 'איפוס מילונים', 'כל רשימות הניהול אופסו לערכי ברירת המחדל.');
  }

  exportSettings(): void {
    const dataStr = JSON.stringify(this.settings, null, 2);
    const dataBlob = new Blob([dataStr], { type: 'application/json' });

    const link = document.createElement('a');
    link.href = URL.createObjectURL(dataBlob);
    link.download = `planmyevents-settings-${new Date().toISOString().split('T')[0]}.json`;
    link.click();

    this.notify('success', 'יוצא בהצלחה', 'ההגדרות יוצאו לקובץ JSON.');
  }

  importSettings(event: any): void {
    const file = event.target.files[0];
    if (!file) {
      return;
    }

    const reader = new FileReader();
    reader.onload = e => {
      try {
        const importedSettings = JSON.parse(e.target?.result as string);
        this.settings = { ...this.settings, ...importedSettings };
        if (this.lookupData) {
          this.syncSettingsWithLookups(this.lookupData);
        }
        this.notify('success', 'יובא בהצלחה', 'קובץ ההגדרות נטען והוחל.');
      } catch (error) {
        this.notify('error', 'שגיאה בשחזור', 'קובץ ההגדרות פגום או לא תקין.');
      }
    };
    reader.readAsText(file);
  }

  clearAllData(): void {
    const keysToKeep = ['appSettings', 'planmyevents_lookupData'];
    const allKeys = Object.keys(localStorage);

    allKeys.forEach(key => {
      if (!keysToKeep.includes(key)) {
        localStorage.removeItem(key);
      }
    });

    this.notify('warn', 'נתוני מערכת נוקו', 'כל הנתונים נמחקו מלבד הגדרות והתאמות מילונים.');
  }

  addListItem(key: LookupListKey): void {
    const value = this.listDrafts[key].trim();
    if (!value) {
      this.notify('warn', 'ערך חסר', 'יש להזין ערך לפני שמירה.');
      return;
    }

    if (this.editableLists[key].includes(value)) {
      this.notify('warn', 'ערך קיים', 'הערך כבר נמצא ברשימה.');
      return;
    }

    this.lookupService.addListItem(key, value);
    this.listDrafts[key] = '';
    this.ensureSettingValues(key, this.lookupService.getList(key));
    this.notify('success', 'נוסף בהצלחה', 'נוסף ערך חדש לרשימה.');
  }

  commitListItem(key: LookupListKey, index: number): void {
    const value = (this.editableLists[key][index] || '').trim();
    const previousValue = this.lookupData?.[key]?.[index] ?? null;
    this.lookupService.updateListItem(key, index, value);
    if (previousValue && value) {
      this.replaceSettingValue(key, previousValue, value);
    }
    this.ensureSettingValues(key, this.lookupService.getList(key));
    this.notify('success', 'עודכן בהצלחה', 'הערך עודכן במילון.');
  }

  removeListItem(key: LookupListKey, index: number): void {
    const removedValue = this.lookupData?.[key]?.[index] ?? null;
    this.lookupService.removeListItem(key, index);
    this.ensureSettingValues(key, this.lookupService.getList(key));
    if (removedValue) {
      this.replaceSettingValue(key, removedValue, '');
    }
    this.notify('warn', 'הערך הוסר', 'הפריט הוסר מהרשימה.');
  }

  resetList(key: LookupListKey): void {
    this.lookupService.resetList(key);
    this.ensureSettingValues(key, this.lookupService.getList(key));
    this.notify('info', 'הרשימה אופסה', 'הרשימה חזרה לערכי ברירת המחדל.');
  }

  addDashboardWidget(group: DashboardWidgetGroup): void {
    const draft = this.dashboardDrafts[group];
    const label = draft.label.trim();
    const description = draft.description.trim();

    if (!label) {
      this.notify('warn', 'שם חסר', 'יש להזין שם לפני הוספת רכיב.');
      return;
    }

    const widget: DashboardWidgetConfig = {
      id: this.generateWidgetId(label),
      label,
      enabled: true,
      description: description || undefined
    };

    this.lookupService.upsertWidget(group, widget);
    this.dashboardDrafts[group] = { label: '', description: '' };
    this.notify('success', 'רכיב נוצר', 'נוסף רכיב חדש ללוח הבקרה.');
  }

  commitWidget(group: DashboardWidgetGroup, index: number): void {
    const widget = this.dashboardCollections[group][index];
    this.lookupService.upsertWidget(group, widget);
    this.notify('success', 'עודכן רכיב', 'הרכיב עודכן בהצלחה.');
  }

  removeWidget(group: DashboardWidgetGroup, index: number): void {
    const widget = this.dashboardCollections[group][index];
    this.lookupService.removeWidget(group, widget.id);
    this.notify('warn', 'רכיב הוסר', 'הרכיב הוסר מלוח הבקרה.');
  }

  resetWidgetGroup(group: DashboardWidgetGroup): void {
    this.lookupService.resetWidgetGroup(group);
    this.notify('info', 'איפוס קבוצה', 'הרכיבים חזרו לברירות המחדל.');
  }

  toggleTheme(): void {
    this.isDarkMode = !this.isDarkMode;
    const newTheme: Theme = this.isDarkMode ? 'dark' : 'light';
    this.themeService.setTheme(newTheme);
    this.notify('success', 'עדכון תמה', `עברת למצב ${this.isDarkMode ? 'כהה' : 'בהיר'}`);
  }

  private buildDefaultSettings(): AppSettings {
    const lookup = this.lookupService.getSnapshot();
    const firstKosher = lookup.kosherTypes[0] || '';
    const firstProductCategory = lookup.productCategories[0] || '';

    return {
      general: {
        appName: 'PlanMyEvents',
        defaultParticipants: 10,
        currency: 'ILS',
        language: 'he',
        theme: 'lara-light-blue'
      },
      dishes: {
        defaultServingSize: 4,
        showPricesInCards: true,
        autoSaveChanges: true,
        defaultCategory: '',
        defaultKosherType: firstKosher,
        showIngredientsCount: true
      },
      events: {
        autoSelectCurrentEvent: true,
        showEventInfoInHeader: true,
        defaultMenuType: '', // menuType now loaded from menu templates API
        maxEventsHistory: 50
      },
      products: {
        defaultView: 'table',
        autoUpdatePrices: false,
        showSupplierInfo: true,
        lowStockThreshold: 5,
        defaultCategory: firstProductCategory
      },
      advanced: {
        enableLogging: false,
        autoBackup: true,
        backupInterval: 7,
        clearDataOnExit: false
      }
    };
  }

  private updateSelectOptions(data: LookupData): void {
    this.kosherTypes = data.kosherTypes.map(value => ({ label: value, value }));
    this.productCategories = data.productCategories.map(value => ({ label: value, value }));
  }

  private syncSettingsWithLookups(data: LookupData): void {
    this.ensureSettingValues('kosherTypes', data.kosherTypes);
    this.ensureSettingValues('productCategories', data.productCategories);
  }

  private ensureSettingValues(key: LookupListKey, values: string[]): void {
    const firstValue = values[0] || '';
    switch (key) {
      case 'kosherTypes':
        if (!values.includes(this.settings.dishes.defaultKosherType)) {
          this.settings.dishes.defaultKosherType = firstValue;
        }
        break;
      case 'productCategories':
        if (!values.includes(this.settings.products.defaultCategory)) {
          this.settings.products.defaultCategory = firstValue;
        }
        break;
      default:
        break;
    }
  }

  private replaceSettingValue(
    key: LookupListKey,
    previousValue: string,
    nextValue: string
  ): void {
    switch (key) {
      case 'kosherTypes':
        if (this.settings.dishes.defaultKosherType === previousValue) {
          this.settings.dishes.defaultKosherType = nextValue;
        }
        break;
      case 'productCategories':
        if (this.settings.products.defaultCategory === previousValue) {
          this.settings.products.defaultCategory = nextValue;
        }
        break;
      default:
        break;
    }
  }

  private generateWidgetId(label: string): string {
    const normalized = label
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '');
    return normalized || `widget-${Date.now()}`;
  }

  private notify(
    severity: 'success' | 'info' | 'warn' | 'error',
    summary: string,
    detail: string
  ): void {
    this.messageService.add({ severity, summary, detail });
  }

  // ========================================
  // Unit Conversions
  // ========================================

  loadMenuTypes(): void {
    this.menuService.getMenuTemplates()
      .pipe(take(1))
      .subscribe({
        next: (templates) => {
          this.menuTypes = templates.map(t => ({ label: t.name, value: t.name }));
        },
        error: () => { /* non-critical, leave empty */ }
      });
  }

  loadUnitConversions(): void {
    this.loadingConversions = true;
    this.retryLoadConversions = 0;
    this.performLoadUnitConversions();
  }

  private performLoadUnitConversions(): void {
    this.unitConversionService.getAll()
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (response) => {
          this.unitConversions = response.items;
          this.loadingConversions = false;
          this.retryLoadConversions = 0;
          this.cdr.markForCheck();
        },
        error: (err) => {
          console.error('Error loading unit conversions:', err);
          
          // Try to seed conversions if first attempt failed
          if (this.retryLoadConversions < this.maxRetries) {
            this.retryLoadConversions++;
            console.log(`Seeding conversions (attempt ${this.retryLoadConversions}/${this.maxRetries})`);
            
            this.unitConversionService.seedConversions()
              .pipe(takeUntil(this.destroy$))
              .subscribe({
                next: () => {
                  console.log('Seed successful, retrying load');
                  // Small delay before retry
                  setTimeout(() => this.performLoadUnitConversions(), 500);
                },
                error: (seedErr) => {
                  console.error('Error seeding conversions:', seedErr);
                  // If seed also failed, give up
                  this.notify('error', 'שגיאה', 'לא ניתן לטעון או להוסיף המרות יחידות מידה');
                  this.loadingConversions = false;
                }
              });
          } else {
            // Max retries reached
            this.notify('error', 'שגיאה', 'לא ניתן לטעון המרות יחידות מידה');
            this.loadingConversions = false;
          }
        }
      });
  }

  addConversion(): void {
    if (!this.newConversion.fromUnit || !this.newConversion.toUnit || !this.newConversion.factor) {
      this.notify('warn', 'שדות חסרים', 'יש למלא את כל השדות');
      return;
    }

    if (this.newConversion.fromUnit === this.newConversion.toUnit) {
      this.notify('warn', 'שגיאה', 'לא ניתן להמיר יחידה לעצמה');
      return;
    }

    this.unitConversionService.create(this.newConversion)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (created) => {
          this.unitConversions.push(created);
          this.newConversion = { fromUnit: '', toUnit: '', factor: 1, description: '' };
          this.notify('success', 'נוסף', 'המרה חדשה נוספה בהצלחה');
          this.cdr.markForCheck();
        },
        error: (err) => {
          const msg = apiErrorMessage(err, 'לא ניתן להוסיף המרה');
          this.notify('error', 'שגיאה', msg);
        }
      });
  }

  updateConversion(conv: UnitConversion): void {
    if (conv.isSystem) return;
    
    this.unitConversionService.update(conv.id, { factor: conv.factor })
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: () => {
          this.notify('success', 'עודכן', 'ערך ההמרה עודכן');
        },
        error: (err) => {
          const msg = apiErrorMessage(err, 'לא ניתן לעדכן ההמרה');
          this.notify('error', 'שגיאה', msg);
        }
      });
  }

  deleteConversion(id: number): void {
    this.unitConversionService.remove(id)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: () => {
          this.unitConversions = this.unitConversions.filter(c => c.id !== id);
          this.notify('success', 'נמחק', 'ההמרה נמחקה');
          this.cdr.markForCheck();
        },
        error: (err) => {
          const msg = apiErrorMessage(err, 'לא ניתן למחוק המרה');
          this.notify('error', 'שגיאה', msg);
        }
      });
  }

  // TrackBy functions for performance optimization
  trackById(index: number, item: any): any {
    return item && item.id ? item.id : index;
  }

  trackByIndex(index: number, item: any): number {
    return index;
  }
}
