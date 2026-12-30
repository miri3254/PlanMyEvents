import { Component, HostListener, OnDestroy, OnInit, ViewChild, ChangeDetectionStrategy, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Observable, Subject, firstValueFrom, from, of } from 'rxjs';
import { take, takeUntil } from 'rxjs/operators';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { InputNumberModule } from 'primeng/inputnumber';
import { SelectModule } from 'primeng/select';
import { ToastModule } from 'primeng/toast';
import { ConfirmDialogModule } from 'primeng/confirmdialog';
import { ConfirmationService, MessageService } from 'primeng/api';
import { TooltipModule } from 'primeng/tooltip';
import { ThemeService, Theme } from '../../core/services/theme.service';
import { UnitConversionService, UnitConversionCreate } from '../../core/services/unit-conversion.service';
import { UnitConversion } from '../../core/models';
import { ApiLookupService } from '../../services/api-lookup.service';
import { ApiEventService } from '../../services/api-event.service';
import { ApiSaveCheckService } from '../../services/api-save-check.service';
import { apiErrorMessage } from '../../core/utils/api-error.util';
import { DriverTextSection, StockTiming } from '../../core/models/api.models';
import { InstructionTextComponent } from '../../shared/instruction-text/instruction-text.component';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { CalculationSettingsComponent, CalculationTab, CALCULATION_TABS } from '../../shared/calculation-settings/calculation-settings.component';
import { DessertSettingsComponent } from '../../shared/dessert-settings/dessert-settings.component';
import { DeleteAllComponent } from '../../shared/delete-all/delete-all.component';
import { ExcelSettingsComponent } from '../../shared/excel-import/excel-settings.component';

type OtherSection = 'desserts' | 'units' | 'waiter' | 'delivery' | 'excel';
type SettingsSectionKey = CalculationTab | OtherSection;
type TextGroup = 'driver' | 'waiter';
interface SettingsSection {
  key: SettingsSectionKey; label: string; icon: string; hint: string;
  /** What can be found inside, for the search. */
  topics: string[];
}
interface SettingsGroup { label: string; sections: SettingsSection[]; }

@Component({
  selector: 'app-settings',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    ButtonModule,
    InputTextModule,
    InputNumberModule,
    SelectModule,
    ToastModule,
    ConfirmDialogModule,
    TooltipModule,
    InstructionTextComponent, RouterLink, DessertSettingsComponent, CalculationSettingsComponent,
    ExcelSettingsComponent, DeleteAllComponent
  ],
  templateUrl: './settings.html',
  styleUrls: ['./settings.scss'],
  providers: [MessageService, ConfirmationService],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class SettingsComponent implements OnInit, OnDestroy {
  private readonly destroy$ = new Subject<void>();

  readonly groups: SettingsGroup[] = [
    { label: 'חישובים לאירוע', sections: [
      { key: 'categories', label: 'קטגוריות התפריטים', icon: 'pi pi-tags', hint: 'שבת, שולחן מתוק, אירוע רגיל ומגשים, ואיזה תפריט שייך לכל קטגוריה',
        topics: ['קטגוריות של תפריטים', 'הוספת קטגוריה', 'קטגוריה לתפריט חדש'] },
      { key: 'waiters', label: 'שולחנות ומלצרים', icon: 'pi pi-users', hint: 'כמה סועדים בשולחן וכמה מלצרים באירוע',
        topics: ['סועדים לשולחן', 'מקומות ערוכים בשולחן מתוק', 'מספר מלצרים', 'מלצרים בשבת'] },
      { key: 'portions', label: 'מנות לאדם', icon: 'pi pi-user-plus', hint: 'כמה מנות יוצאות לכל אדם בשולחן מתוק ובמגשים',
        topics: ['מנות לאדם בשולחן מתוק', 'מנות לאדם בתפריט מגשים'] },
      { key: 'drinks', label: 'שתייה, לחמניות ומפות', icon: 'pi pi-shopping-bag', hint: 'כמה סועדים מספיק להם בקבוק, וכמה לחמניות, מפות ומציות יוצאות',
        topics: ['שתייה, בקבוק לכמה סועדים', 'לחמניות לסועד', 'מפות', 'ספייר למפות', 'מפות באירוע מגשים', 'מציות', 'הכפלה בשבת'] },
      { key: 'garnish', label: 'תוספות, סלטים ובשר', icon: 'pi pi-list', hint: 'כמה מכינים מכל תוספת, רוטב, סלט ובשר',
        topics: ['תוספות ורטבים', 'סלטים חיים', 'סלט לשליחה', 'בשר, רולדה וחזה עוף'] },
      { key: 'desserts', label: 'קינוחים', icon: 'pi pi-star', hint: 'רשימת הקינוחים, סטים ואחוזים, ומה הלקוח משלם',
        topics: ['קינוחים לסועד', 'סטים של קינוחים', 'מחיר הקינוחים'] },
      { key: 'fixed', label: 'פריטים קבועים', icon: 'pi pi-check-square', hint: 'ציוד שיוצא לכל אירוע בלי קשר למנות',
        topics: ['כפפות, אשפתונים ומלח', 'מלחיות', 'ברכונים', 'ספייר', 'כלי מלצר'] },
      { key: 'rounding', label: 'עיגולים', icon: 'pi pi-sort-numeric-up', hint: 'מה עושים כשיוצא חלק של יחידה',
        topics: ['עיגול למעלה או למטה', 'עיגול לחמניות, מפות, מציות ומלצרים', 'עיגול מנות, בשר ותוספות'] },
      { key: 'prices', label: 'מחירים ועמלות', icon: 'pi pi-credit-card', hint: 'תוספת עריכה בתשלום ועמלת אשראי',
        topics: ['תוספת עריכה במגשים', 'עריכה מלאה בשולחן מתוק', 'עמלת אשראי', 'מע"מ', 'תשלומים'] },
    ] },
    { label: 'אירועים ומלאי', sections: [
      { key: 'events', label: 'אירועים', icon: 'pi pi-calendar', hint: 'סוגי השמחות ואזהרות',
        topics: ['סוגי השמחות', 'אזהרה על מספר אורחים חריג', 'אזהרה על שינוי מספר הסועדים'] },
      { key: 'stock', label: 'מלאי וקניות', icon: 'pi pi-box', hint: 'מתי המלאי יורד, אזהרה על כמות חריגה, קטגוריות ורזרבה',
        topics: ['מתי יורד המלאי', 'אזהרה על מלאי חריג', 'קטגוריות מוצרים', 'רזרבה ברשימת הקניות'] },
      { key: 'units', label: 'יחידות מידה', icon: 'pi pi-calculator', hint: 'יחידות תפוקה למנות והמרות בין יחידות',
        topics: ['יחידות תפוקה, גסטרונום ומגש', 'המרות בין יחידות, כף וכפית', 'המרה מותאמת אישית'] },
    ] },
    { label: 'דפים להדפסה', sections: [
      { key: 'waiter', label: 'מלצר וסיכום אירוע', icon: 'pi pi-user', hint: 'הוראות העריכה, נהלי העבודה למלצר והשאלות בדף סיכום האירוע',
        topics: ['הוראות עריכה', 'נהלי עבודה למלצר', 'הגשת לחמניות ומציות', 'שאלות בסיכום האירוע'] },
      { key: 'delivery', label: 'משלוח ומוביל', icon: 'pi pi-truck', hint: 'הערות מוכנות, הוראות למוביל ופריטים שחוזרים',
        topics: ['הערות משלוח', 'הוראות למוביל', 'פריטים שחוזרים לקייטרינג'] },
    ] },
    { label: 'מערכת', sections: [
      { key: 'display', label: 'תצוגה וגיבוי', icon: 'pi pi-palette', hint: 'מצב בהיר או כהה, מסך הבית, גיבויים ומחיקת כל המידע',
        topics: ['מצב כהה', 'אירועים קרובים במסך הבית', 'גרף ההכנסות', 'כמה גיבויים לשמור', 'מחיקת כל המידע'] },
      { key: 'excel', label: 'ייבוא מאקסל', icon: 'pi pi-file-excel', hint: 'הורדת תבניות מוכנות והעלאת נתונים מאקסל, לכל נושא או לכל המערכת יחד',
        topics: ['תבניות אקסל', 'העלאת נתונים'] },
    ] },
  ];
  private readonly sections = this.groups.flatMap(group => group.sections);
  section: SettingsSectionKey = 'waiters';
  /** A section stays alive once opened, so moving between sections never drops what is being typed. */
  opened: Partial<Record<SettingsSectionKey, boolean>> = {};
  /** The part of the calculations that is shown; all the parts are one component with one save. */
  calculationTab: CalculationTab | null = 'waiters';
  calculationsOpened = false;
  unsavedTabs: CalculationTab[] = [];
  search = '';
  /** Links from other screens, and names from before the page was split (2026-12-28). */
  private readonly oldNames: Record<string, SettingsSectionKey> = { calculations: 'waiters' };
  /** Subjects that are only in the Tools page since 2026-12-30; an old link opens the tab there. */
  private readonly movedToTools: Record<string, string> = {
    tools: 'templates', kits: 'templates', 'table-setting': 'table-setting', 'dish-types': 'defaults' };

  /** The menu: everything, or what fits the search with the topics that fit. */
  visibleGroups: { label: string; sections: { section: SettingsSection; found: string[] }[] }[] = [];

  filterSections(): void {
    const words = this.search.trim().split(/\s+/).filter(Boolean);
    const fits = (text: string) => words.every(word => text.includes(word));
    this.visibleGroups = this.groups.map(group => ({
      label: group.label,
      sections: group.sections.map(section => ({ section, found: words.length ? section.topics.filter(fits) : [] }))
        .filter(({ section, found }) => found.length || fits(`${section.label} ${section.hint} ${section.topics.join(' ')}`)),
    })).filter(group => group.sections.length);
  }

  setUnsaved(tabs: CalculationTab[]): void {
    this.unsavedTabs = tabs;
    this.cdr.markForCheck();
  }

  @ViewChild(DessertSettingsComponent) desserts?: DessertSettingsComponent;

  /** The subjects with changes that wait for a save button. */
  private everythingDeleted = false;

  unsavedSubjects(): string[] {
    if (this.everythingDeleted) return []; // drafts of data that is gone
    const keys = new Set<SettingsSectionKey>(this.unsavedTabs);
    if (this.desserts?.dirty) keys.add('desserts');
    if (this.stockTimingChanged) keys.add('stock');
    if (this.driverTextSections['waiter'].some(text => this.isDriverTextDirty(text))) keys.add('waiter');
    if (this.driverTextSections['driver'].some(text => this.isDriverTextDirty(text))) keys.add('delivery');
    return this.sections.filter(section => keys.has(section.key)).map(section => section.label);
  }

  /** Moving to another page: asks before throwing away unsaved changes; answers true at once when there are none. */
  confirmLeave(): Observable<boolean> {
    const subjects = this.unsavedSubjects();
    if (!subjects.length) return of(true);
    return new Observable<boolean>(observer => {
      const answer = (leave: boolean) => { observer.next(leave); observer.complete(); };
      this.confirmationService.confirm({
        header: 'שינויים שלא נשמרו',
        message: `יש שינויים שלא נשמרו: ${subjects.join(' · ')}. לצאת בלי לשמור?`,
        icon: 'pi pi-exclamation-triangle',
        acceptLabel: 'יציאה בלי שמירה',
        rejectLabel: 'חזרה להגדרות',
        accept: () => answer(true),
        reject: () => answer(false),
      });
    });
  }

  /** Refresh or closing the browser tab: the browser shows its own question. */
  @HostListener('window:beforeunload', ['$event'])
  onBeforeUnload(event: BeforeUnloadEvent): void {
    if (this.unsavedSubjects().length) event.preventDefault();
  }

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

  eventCategories: string[] = [];
  newEventCategory = '';
  loadingEventCategories = false;
  // Dish yield containers (גסטרונום / מגש...) — backend lookup "dish_yield_units"
  dishYieldUnits: string[] = [];
  newDishYieldUnit = '';

  constructor(
    private messageService: MessageService,
    private themeService: ThemeService,
    private unitConversionService: UnitConversionService,
    private apiLookupService: ApiLookupService,
    private apiEventService: ApiEventService,
    private cdr: ChangeDetectorRef,
    private saveCheckService: ApiSaveCheckService,
    private route: ActivatedRoute,
    private router: Router,
    private confirmationService: ConfirmationService
  ) {
    this.isDarkMode = this.themeService.getCurrentTheme() === 'dark';
  }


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
      error: () => this.notify('error', 'שגיאה', 'לא ניתן לטעון את מספר האורחים לאזהרה.'),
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

  /** Tablecloths of a tray event, unless the event has its own number (user 2026-12-27). */
  trayTablecloths: number | null = null;
  private savedTrayTablecloths: number | null = null;

  private loadTrayTablecloths(): void {
    this.apiEventService.getTrayTablecloths().pipe(takeUntil(this.destroy$)).subscribe({
      next: ({ quantity }) => { this.trayTablecloths = this.savedTrayTablecloths = quantity; this.cdr.markForCheck(); },
      error: () => this.notify('error', 'שגיאה', 'לא ניתן לטעון את מספר המפות.'),
    });
  }

  saveTrayTablecloths(): void {
    if (this.trayTablecloths == null) this.trayTablecloths = this.savedTrayTablecloths; // an empty field goes back; 0 is a value
    if (this.trayTablecloths == null || this.trayTablecloths === this.savedTrayTablecloths) return;
    this.apiEventService.setTrayTablecloths(this.trayTablecloths).pipe(takeUntil(this.destroy$)).subscribe({
      next: ({ quantity }) => {
        this.trayTablecloths = this.savedTrayTablecloths = quantity;
        this.notify('success', 'נשמר', `ברירת המחדל לאירוע מגשים: ${quantity} מפות.`);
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
      error: () => this.notify('error', 'שגיאה', 'לא ניתן לטעון את הכמות לאזהרה.'),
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

  private show(key: SettingsSectionKey): void {
    this.section = key;
    this.opened[key] = true;
    this.calculationTab = CALCULATION_TABS.find(tab => tab === key) || null;
    if (this.calculationTab) this.calculationsOpened = true;
    this.cdr.markForCheck();
    // On a phone the subjects are one scrolling row; keep the chosen one in sight
    setTimeout(() => document.querySelector('.settings-nav-item.active')?.scrollIntoView({ block: 'nearest', inline: 'center' }));
  }

  selectSection(key: SettingsSectionKey): void {
    this.show(key);
    this.router.navigate([], { relativeTo: this.route, fragment: key, replaceUrl: true });
  }

  get currentSection(): SettingsSection {
    return this.sections.find(s => s.key === this.section)!;
  }

  /** Ready-made notes ticked in the delivery tab of an event. The whole list is saved on every change. */
  deliveryNotes: string[] = [];
  private savedDeliveryNotes: string[] = [];
  newDeliveryNote = '';

  private applyDeliveryNotes(notes: { note: string }[]): void {
    this.savedDeliveryNotes = notes.map(n => n.note);
    this.deliveryNotes = [...this.savedDeliveryNotes];
    this.cdr.markForCheck();
  }

  private loadDeliveryNotes(): void {
    this.apiEventService.getDeliveryNoteTemplates().pipe(takeUntil(this.destroy$)).subscribe({
      next: notes => this.applyDeliveryNotes(notes),
      error: () => this.notify('error', 'שגיאה', 'לא ניתן לטעון את הערות המשלוח.'),
    });
  }

  saveDeliveryNotes(notes = this.deliveryNotes): void {
    const wanted = notes.map(n => n.trim()).filter(Boolean);
    if (JSON.stringify(wanted) === JSON.stringify(this.savedDeliveryNotes)) { this.deliveryNotes = [...wanted]; return; }
    this.changeList(() => this.apiEventService.saveDeliveryNoteTemplates(wanted)).subscribe({
      next: saved => { this.applyDeliveryNotes(saved); this.notify('success', 'נשמר', 'הערות המשלוח עודכנו. אירועים קיימים לא השתנו.'); },
      error: err => { this.notify('error', 'שגיאה', apiErrorMessage(err, 'לא ניתן לשמור.')); this.loadDeliveryNotes(); },
    });
  }

  addDeliveryNote(): void {
    const note = this.newDeliveryNote.trim();
    if (!note) return;
    this.newDeliveryNote = '';
    this.saveDeliveryNotes([...this.deliveryNotes, note]);
  }

  removeDeliveryNote(index: number): void {
    this.saveDeliveryNotes(this.deliveryNotes.filter((_, i) => i !== index));
  }

  /** Everything was deleted: the page starts again, so no list or draft of before the deletion stays anywhere. */
  reloadAfterDelete(): void {
    this.everythingDeleted = true;
    this.restartPage();
  }

  protected restartPage(): void {
    window.location.reload();
  }

  /** An import may change any setting: the other sections are built again when they are opened. */
  reloadAfterImport(): void {
    this.opened = { excel: true };
    this.calculationsOpened = false;
    this.unsavedTabs = [];
    this.loadAll();
  }

  private loadAll(): void {
    this.loadStockTiming();
    this.loadGuestWarning();
    this.loadTrayTablecloths();
    this.loadStockWarning();
    this.loadUnitConversions();
    this.loadDeliveryNotes();
    this.loadEventCategories();
  }

  ngOnInit(): void {
    this.loadAll();
    this.filterSections();
    // The event screen links to /settings#desserts
    this.route.fragment.pipe(takeUntil(this.destroy$)).subscribe(fragment => {
      const toolsTab = this.movedToTools[fragment || ''];
      if (toolsTab) {
        this.router.navigate(['/tools'], { queryParams: { tab: toolsTab }, replaceUrl: true });
        return;
      }
      const found = this.sections.find(s => s.key === (this.oldNames[fragment || ''] || fragment));
      if (found || !fragment) this.show(found?.key || this.section);
    });

    this.themeService.theme$
      .pipe(takeUntil(this.destroy$))
      .subscribe(theme => {
        this.isDarkMode = theme === 'dark';
        this.cdr.markForCheck();
      });
  }

  /** Editable lines of the documents (backend lookup lists). */
  readonly driverSections = [
    { key: 'driver_return_fixed', group: 'driver', title: 'פריטים שאמורים לחזור לקייטרינג', item: 'פריט',
      hint: 'מודפסים בדף החזור, והמוביל מסמן מה חזר.' },
    { key: 'product_categories', group: 'stock', title: 'קטגוריות מוצרים', item: 'קטגוריה',
      hint: 'רשימת הקניות מחולקת לפי הקטגוריות, בסדר שמופיע כאן. שינוי שם משנה אותו גם במוצרים. קטגוריה שיש בה מוצרים לא נמחקת.' },
    { key: 'event_summary_questions', group: 'waiter', title: 'שאלות בדף סיכום האירוע', item: 'שאלה',
      hint: 'השאלות שעונים עליהן אחרי האירוע, עם שורה לכתיבת התשובה.' },
  ];
  /** Fixed texts of the driver and waiter sheets (rich text), default for every event. */
  driverTextSections: Record<string, DriverTextSection[]> = { driver: [], waiter: [] };
  driverTextDrafts: Record<string, string> = {};

  loadDriverTextSections(): void {
    for (const group of ['driver', 'waiter'] as const) {
      this.apiEventService.getDriverTexts(group).pipe(take(1)).subscribe({
        next: sections => { this.applyDriverTextSections(group, sections); },
        error: () => this.notify('error', 'שגיאה', 'לא ניתן לטעון את הנוסחים הקבועים.')
      });
    }
  }

  private applyDriverTextSections(group: TextGroup, sections: DriverTextSection[]): void {
    this.driverTextSections[group] = sections;
    this.driverTextDrafts = { ...this.driverTextDrafts, ...Object.fromEntries(sections.map(section => [section.key, section.html])) };
    this.cdr.markForCheck();
  }

  isDriverTextDirty(section: DriverTextSection): boolean {
    return (this.driverTextDrafts[section.key] ?? section.html) !== section.html;
  }

  saveDriverTextSection(group: TextGroup, section: DriverTextSection): void {
    this.apiEventService.saveDriverText(section.key, this.driverTextDrafts[section.key] ?? '', group).pipe(take(1)).subscribe({
      next: sections => { this.applyDriverTextSections(group, sections); this.notify('success', 'נשמר', `"${section.title}" עודכן לכל האירועים.`); },
      error: () => this.notify('error', 'שגיאה', 'לא ניתן לשמור.')
    });
  }

  resetDriverTextSection(group: TextGroup, section: DriverTextSection): void {
    this.apiEventService.resetDriverText(section.key, group).pipe(take(1)).subscribe({
      next: sections => { this.applyDriverTextSections(group, sections); this.notify('success', 'שוחזר', `"${section.title}" חזר לנוסח המקורי.`); },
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
      next: () => { this.notify('success', 'נשמר', 'השורה עודכנה.'); },
      error: err => { this.notify('error', 'לא עודכן', this.reason(err)); this.reloadDriverTexts(); }
    });
  }

  private reason(err: { error?: { detail?: unknown } }): string {
    return typeof err?.error?.detail === 'string' ? err.error.detail : 'אפשר לנסות שוב.';
  }

  deleteDriverLine(key: string, index: number): void {
    this.changeList(() => this.apiLookupService.deleteLookupValue(key, index)).subscribe({
      next: () => { this.reloadDriverTexts(); },
      error: err => this.notify('error', 'לא נמחק', this.reason(err))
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
        this.measurementUnitsOptions = (data.measurement_units || []).map(value => ({ label: value, value }));
        this.applyDriverTexts(data);
        this.loadDriverTextSections();
        this.loadingEventCategories = false;
        this.cdr.markForCheck();
      },
      error: () => {
        this.loadingEventCategories = false;
        this.notify('error', 'שגיאה', 'לא ניתן לטעון את סוגי השמחות.');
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
        this.notify('success', 'נוסף בהצלחה', 'סוג השמחה נוסף.');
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
        this.notify('success', 'נשמר', 'סוג השמחה עודכן.');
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

  toggleTheme(): void {
    this.isDarkMode = !this.isDarkMode;
    const newTheme: Theme = this.isDarkMode ? 'dark' : 'light';
    this.themeService.setTheme(newTheme);
    this.notify('success', 'התצוגה הוחלפה', `מצב ${this.isDarkMode ? 'כהה' : 'בהיר'}`);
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
          this.applyConversions(response.items);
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

  /** Each pair is shown once, the natural way round (1 spoon = 15 g); the server keeps the other direction. */
  conversionParts: { label: string; rows: UnitConversion[] }[] = [];
  private savedFactors = new Map<number, number>();

  private applyConversions(items: UnitConversion[]): void {
    const metric = ['ק"ג', 'ליטר', 'גרם', 'מ"ל', 'מ"ג'];
    const kitchen = ['כוס', 'כף', 'כפית', 'קורט'];
    const size = (unit: string) => metric.includes(unit) ? 100 + metric.indexOf(unit) : kitchen.includes(unit) ? 50 + kitchen.indexOf(unit) : 0;
    const shown = items.filter(row => {
      const other = items.find(item => item.fromUnit === row.toUnit && item.toUnit === row.fromUnit);
      const order = size(row.fromUnit) - size(row.toUnit);
      return !other || order < 0 || (order === 0 && row.id < other.id);
    });
    this.unitConversions = items;
    this.savedFactors = new Map(items.map(row => [row.id, row.factor]));
    this.conversionParts = [
      { label: 'המרות שאפשר לשנות', rows: shown.filter(row => !row.isSystem) },
      { label: 'המרות קבועות', rows: shown.filter(row => row.isSystem) },
    ];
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
        next: () => {
          this.loadUnitConversions();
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
    if (conv.isSystem || conv.factor === this.savedFactors.get(conv.id)) return;
    if (!conv.factor) { conv.factor = this.savedFactors.get(conv.id)!; return; } // an empty field goes back

    this.unitConversionService.update(conv.id, { factor: conv.factor })
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: () => {
          this.loadUnitConversions();
          this.notify('success', 'עודכן', `1 ${conv.fromUnit} = ${conv.factor} ${conv.toUnit}. עלות המנות והטיוטות חושבו מחדש.`);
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
          this.loadUnitConversions();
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
