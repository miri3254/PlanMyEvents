import { EventTableSettingComponent } from '../../shared/table-settings/event-table-setting.component';
import { EquipmentListComponent } from '../../shared/equipment-list/equipment-list.component';
import { Component, HostListener, OnDestroy, OnInit } from '@angular/core';
import { ExcelImportComponent } from '../../shared/excel-import/excel-import.component';
import { DeleteAllComponent } from '../../shared/delete-all/delete-all.component';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, ActivatedRoute } from '@angular/router';
import { PanelModule } from 'primeng/panel';
import { ButtonModule } from 'primeng/button';
import { TagModule } from 'primeng/tag';
import { BadgeModule } from 'primeng/badge';
import { DialogModule } from 'primeng/dialog';
import { TableModule } from 'primeng/table';
import { Tabs, TabPanel, TabList, TabPanels, Tab } from 'primeng/tabs';
import { ToastModule } from 'primeng/toast';
import { ConfirmDialogModule } from 'primeng/confirmdialog';
import { SelectButtonModule } from 'primeng/selectbutton';
import { RouterLink } from '@angular/router';
import { SelectModule } from 'primeng/select';
import { SkeletonModule } from 'primeng/skeleton';
import { TooltipModule } from 'primeng/tooltip';
import { InputTextModule } from 'primeng/inputtext';
import { InputNumberModule } from 'primeng/inputnumber';
import { DatePickerModule } from 'primeng/datepicker';
import { LoadingOverlayComponent } from '../../shared/loading-overlay/loading-overlay.component';
import { MessageService, ConfirmationService } from 'primeng/api';
import { Subject, Observable, EMPTY, of } from 'rxjs';
import { take, takeUntil, catchError, map, switchMap, tap, debounceTime } from 'rxjs/operators';
import { FieldHint, FieldHintsComponent } from '../../shared/field-hints/field-hints.component';
import { InstructionTextComponent } from '../../shared/instruction-text/instruction-text.component';
import { ApiEventService } from '../../services/api-event.service';
import { ApiProductService } from '../../services/api-product.service';
import { ApiLookupService } from '../../services/api-lookup.service';
import { apiErrorMessage } from '../../core/utils/api-error.util';
import { ApiMenuService } from '../../services/api-menu.service';
import { ApiToolService } from '../../services/api-tool.service';
import { MenuTemplate } from '../../models/menu.model';
import { 
  ApiEvent, 
  ApiProduct,
  ApiTool,
  EventCreate, 
  EventPricePreview,
  EventUpdate, 
  EventStatusUpdate, 
  EventsQueryParams,
  DeliveryNoteTemplate,
  DocumentFormat,
  DriverTextSection,
  EventDocumentKind,
  LookupValue,
  EventCalculationSummary,
  CalculationRequirement,
  RollSplit,
  ExtraProduct,
  EventTableSetting,
  EventToolSetItem,
  SeatingSide
} from '../../core/models/api.models';
import { CalendarDay, HebrewDateParts, EventStatus, Event, EventOwner, EVENT_STATUSES } from '../../core/models';
import {
  buildHebrewMonthOptions,
  formatHebrewMonthTitle,
  getHebrewMonthLength,
  getHebrewYearsRange,
  hebrewPartsToGregorian,
  renderHebrewLabelFromParts,
  sanitizeHebrewParts,
  shiftHebrewMonth,
  toHebrewParts,
  hebrewDayToLetters,
  hebrewYearToGematriya
} from '../../core/utils/hebrew-date.util';

type ManualCalculationToolRow = {
  tool_id?: number | null;
  name?: string;
  quantity: number;
  is_reusable: boolean;
  notes?: string;
};

/** Compares what the server returns with what the form sends: empty is empty, row ids don't count. */
function sameValue(a: unknown, b: unknown): boolean {
  const plain = (value: unknown) => JSON.stringify(value ?? null, (key, v) =>
    key === 'id' || key === 'event_id' || key === 'created_at' || key === 'updated_at' ? undefined : v ?? undefined);
  return plain(a === '' ? null : a) === plain(b === '' ? null : b);
}

/** Field names for the "changed in another window" question; the rest are "פרטים נוספים". */
const EVENT_FIELD_LABELS: Record<string, string> = {
  name: 'שם', event_category: 'קטגוריה', menu_type: 'תפריט', date: 'תאריך', event_time: 'שעה', guest_count: 'מספר אורחים',
  notes: 'הערות', address: 'כתובת', city: 'עיר', owners: 'בעלי האירוע', status: 'סטטוס', is_real_dishes: 'סוג כלים',
  dishware_type: 'סוג כלים', venue_name: 'אולם', floor: 'קומה', access_code: 'קוד כניסה', access_notes: 'הערות גישה',
  onsite_contact_name: 'איש קשר במקום', onsite_contact_phone: 'איש קשר במקום', hall_owner_name: 'בעל האולם', hall_owner_phone: 'בעל האולם',
  seating_sides: 'סידור הישיבה', boxes: 'ארגזים', driver_texts: 'הוראות למוביל', delivery_contents_notes: 'הערות להובלה',
  last_minute_items: 'דברים לרגע האחרון', equipment_dropoff_location: 'מקום הנחת הציוד', delivery_special_notes: 'הערות להובלה',
};

// Helper function to convert ApiEvent to local Event
function mapApiEventToEvent(apiEvent: ApiEvent): Event {
  const owners = apiEvent.owners?.map(o => ({
    name: o.name,
    phone: o.phone,
    email: o.email,
    order: o.order
  })) || [];
  
  return {
    id: apiEvent.id,
    name: apiEvent.name,
    parentEventId: apiEvent.parent_event_id ?? null,
    meals: apiEvent.meals || [],
    mealsTotalPrice: apiEvent.meals_total_price ?? null,
    eventCategory: apiEvent.event_category,
    menuType: apiEvent.menu_type,
    guestCount: apiEvent.guest_count,
    date: apiEvent.date,
    eventTime: apiEvent.event_time,
    hebrewDate: apiEvent.hebrew_date,
    daySequenceNumber: apiEvent.day_sequence_number,
    daySequenceColor: apiEvent.day_sequence_color,
    status: apiEvent.status as EventStatus,
    notes: apiEvent.notes,
    address: apiEvent.address,
    city: apiEvent.city,
    isRealDishes: apiEvent.is_real_dishes,
    stockDeductedAt: apiEvent.stock_deducted_at ?? null,
    stockDifference: apiEvent.stock_difference || [],
    source: apiEvent,
    // Pricing fields
    basePricePerGuest: apiEvent.base_price_per_guest,
    realDishesExtraPerGuest: apiEvent.real_dishes_extra_per_guest ?? 0,
    calculatedPrice: apiEvent.calculated_price ?? 0,
    finalPrice: apiEvent.final_price ?? undefined,
    discountPercent: apiEvent.discount_percent ?? 0,
    discountAmount: apiEvent.discount_amount ?? 0,
    totalPrice: apiEvent.total_price,
    owners: owners,
    dishes: apiEvent.dishes?.map(d => ({
      dishId: d.dish_id,
      quantity: d.quantity,
      isGift: d.is_gift,
      isDraft: d.is_draft,
      snapshotBasePrice: d.snapshot_base_price,
      snapshotClientPrice: d.snapshot_client_price,
      currentBasePrice: d.current_base_price,
      dishName: d.dish_name,
      dishKosherType: d.dish_kosher_type,
      categoryNameHebrew: d.category_name_hebrew
    })) || [],
    createdAt: apiEvent.created_at ? new Date(apiEvent.created_at) : undefined,
    waiterCount: apiEvent.waiter_count,
    tableCount: apiEvent.table_count,
    venueName: apiEvent.venue_name,
    floor: apiEvent.floor,
    hasElevator: apiEvent.has_elevator,
    accessCode: apiEvent.access_code,
    onsiteContactName: apiEvent.onsite_contact_name,
    onsiteContactPhone: apiEvent.onsite_contact_phone,
    hallOwnerName: apiEvent.hall_owner_name,
    hallOwnerPhone: apiEvent.hall_owner_phone,
    seatingSides: apiEvent.seating_sides || [],
    hasNearbyParking: apiEvent.has_nearby_parking,
    hasBackEntrance: apiEvent.has_back_entrance,
    requiresCarts: apiEvent.requires_carts,
    accessNotes: apiEvent.access_notes,
    dishwareType: apiEvent.dishware_type,
    deliveryContentsNotes: apiEvent.delivery_contents_notes,
    lastMinuteItems: apiEvent.last_minute_items,
    equipmentDropoffLocation: apiEvent.equipment_dropoff_location,
    checkRefrigerator: apiEvent.check_refrigerator,
    checkFreezer: apiEvent.check_freezer,
    checkHotPlate: apiEvent.check_hot_plate,
    connectGas: apiEvent.connect_gas,
    putInRefrigerator: apiEvent.put_in_refrigerator,
    putInFreezer: apiEvent.put_in_freezer,
    putOnHotPlate: apiEvent.put_on_hot_plate,
    countBoxes: apiEvent.count_boxes,
    checkDrinks: apiEvent.check_drinks,
    checkRolls: apiEvent.check_rolls,
    deliverySpecialNotes: apiEvent.delivery_special_notes,
    selectedDeliveryNoteTemplateIds: apiEvent.selected_delivery_note_template_ids || [],
    driverTexts: apiEvent.driver_texts || {},
    deliveryNotes: apiEvent.delivery_notes?.map(note => ({
      id: note.id,
      templateId: note.template_id,
      note: note.note
    })) || [],
    boxes: apiEvent.boxes?.map(box => ({
      id: box.id,
      boxType: box.box_type,
      quantity: box.quantity,
      notes: box.notes
    })) || [],
    totalBoxes: apiEvent.total_boxes || 0,
  };
}

// Event status constants - תואם בקנד
const EVENT_STATUS_OPTIONS: { label: string; value: EventStatus }[] = [
  { label: 'טיוטה', value: 'טיוטה' },
  { label: 'אושר', value: 'מאושר' },
  { label: 'עבר', value: 'הסתיים' },
  { label: 'בוטל', value: 'בוטל' }
];

const EVENT_STATUS_DISPLAY: { [key in EventStatus]: { label: string; severity: string; icon: string; class: string } } = {
  'טיוטה': { label: 'טיוטה', severity: 'secondary', icon: 'pi pi-file-edit', class: 'draft' },
  'מאושר': { label: 'אושר', severity: 'info', icon: 'pi pi-check-circle', class: 'approved' },
  'הסתיים': { label: 'עבר', severity: 'success', icon: 'pi pi-history', class: 'past' },
  'בוטל': { label: 'בוטל', severity: 'danger', icon: 'pi pi-ban', class: 'cancelled' }
};

const EVENT_STATUS_TRANSITIONS: Record<EventStatus, EventStatus[]> = {
  [EVENT_STATUS_OPTIONS[0].value]: [EVENT_STATUS_OPTIONS[1].value, EVENT_STATUS_OPTIONS[3].value],
  [EVENT_STATUS_OPTIONS[1].value]: [EVENT_STATUS_OPTIONS[2].value, EVENT_STATUS_OPTIONS[3].value, EVENT_STATUS_OPTIONS[0].value],
  [EVENT_STATUS_OPTIONS[2].value]: [],
  [EVENT_STATUS_OPTIONS[3].value]: [EVENT_STATUS_OPTIONS[0].value],
} as Record<EventStatus, EventStatus[]>;

type EventFilterKey = 'all' | 'past' | 'cancelled' | 'completed';
type CalendarViewMode = 'gregorian' | 'hebrew';
type DateInputMode = 'gregorian' | 'hebrew';
type EventTimeFilter = 'all' | 'today' | 'thisWeek' | 'thisMonth' | 'upcoming' | 'past';
type EventDishFilter = 'all' | 'withDishes' | 'withoutDishes' | 'withGiftDishes';
type EventDetailTab = 'overview' | 'edit' | 'calculations';

interface EventFilterButton {
  key: EventFilterKey;
  label: string;
}

interface TableclothRow {
  shape: string;
  quantity: number | null;
  mode: 'add' | 'replace';
  name?: string;
}

interface EventFormModel {
  id?: number;
  name: string;
  eventCategory: string;
  guestCount: number;
  menuType: string;
  status: EventStatus;
  notes?: string;
  eventDate: Date;
  eventTime?: string;
  hebrewParts: HebrewDateParts;
  hebrewLabel: string;
  
  // מיקום
  address?: string;
  city?: string;
  
  // כלים
  isRealDishes: boolean;  // כלים אמיתיים (לא חד"פ)
  
  // בעלי אירוע דינמיים
  owners: EventOwner[];
  venueName?: string;
  floor?: number;
  hasElevator: boolean;
  accessCode?: string;
  onsiteContactName?: string;
  onsiteContactPhone?: string;
  hallOwnerName?: string;
  hallOwnerPhone?: string;
  seatingSides: SeatingSide[];
  hasNearbyParking: boolean;
  hasBackEntrance: boolean;
  requiresCarts: boolean;
  accessNotes?: string;
  dishwareType: string;
  deliveryContentsNotes?: string;
  lastMinuteItems?: string;
  equipmentDropoffLocation?: string;
  checkRefrigerator: boolean;
  checkFreezer: boolean;
  checkHotPlate: boolean;
  connectGas: boolean;
  putInRefrigerator: boolean;
  putInFreezer: boolean;
  putOnHotPlate: boolean;
  countBoxes: boolean;
  checkDrinks: boolean;
  checkRolls: boolean;
  deliverySpecialNotes?: string;
  selectedDeliveryNoteTemplateIds: number[];
  earlierDeliveryNotes?: { templateId: number; note: string }[]; // as saved in this event
  /** This event's own copy of driver sheet text blocks; null/missing = Settings default. */
  driverTexts: Record<string, string | null>;
  boxes: { boxType: string; quantity: number; notes?: string }[];
}

// ממשק לבעל אירוע בטופס
interface FormEventOwner {
  name: string;
  phone: string;
  email: string;
}

interface CalendarRange {
  start: Date;
  end: Date;
}

@Component({
  selector: 'app-events',
  standalone: true,
  imports: [
    ExcelImportComponent, DeleteAllComponent,
    EquipmentListComponent,
    EventTableSettingComponent,
    RouterLink,
    CommonModule,
    FormsModule,
    PanelModule,
    ButtonModule,
    TagModule,
    BadgeModule,
    DialogModule,
    TableModule,
    Tabs,
    TabPanel,
    TabList,
    TabPanels,
    Tab,
    ToastModule,
    ConfirmDialogModule,
    SelectButtonModule,
    SelectModule,
    SkeletonModule,
    TooltipModule,
    InputTextModule,
    InputNumberModule,
    DatePickerModule,
    LoadingOverlayComponent,
    FieldHintsComponent,
    InstructionTextComponent
  ],
  templateUrl: './events.component.html',
  styleUrls: ['./events.component.scss'],
  providers: [MessageService, ConfirmationService]
})
export class EventsComponent implements OnInit, OnDestroy {
  getGiftDishes(event: Event) {
    return (event.dishes || []).filter(dish => dish.isGift);
  }

  readonly statusOptions = EVENT_STATUS_OPTIONS;
  readonly statusDisplay = EVENT_STATUS_DISPLAY;
  readonly filterButtons: EventFilterButton[] = [
    { key: 'all', label: 'כל האירועים' },
    { key: 'past', label: 'אירועים שהיו' },
    { key: 'cancelled', label: 'אירועים שהתבטלו' },
    { key: 'completed', label: 'אירועים שהסתיימו' },
  ];
  // מוסתר זמנית: תמיכה בתאריכים עבריים
  // readonly viewModeOptions = [
  //   { label: 'לוח לועזי', value: 'gregorian' },
  //   { label: 'תאריכים עבריים', value: 'hebrew' }
  // ];
  readonly dateModeOptions = [
    { label: 'תאריך לועזי', value: 'gregorian' },
    { label: 'תאריך עברי', value: 'hebrew' }
  ];
  readonly pageLayoutOptions = [
    { label: 'רשימת אירועים', value: 'list-first', icon: 'pi pi-list' },
    { label: 'לוח חודשי', value: 'calendar-first', icon: 'pi pi-calendar' }
  ];
  readonly timeFilterOptions: { label: string; value: EventTimeFilter }[] = [
    { label: 'כל התאריכים', value: 'all' },
    { label: 'היום', value: 'today' },
    { label: 'השבוע', value: 'thisWeek' },
    { label: 'החודש', value: 'thisMonth' },
    { label: 'עתידיים', value: 'upcoming' },
    { label: 'עברו', value: 'past' }
  ];
  readonly dishFilterOptions: { label: string; value: EventDishFilter }[] = [
    { label: 'כל האירועים', value: 'all' },
    { label: 'עם מנות', value: 'withDishes' },
    { label: 'בלי מנות', value: 'withoutDishes' },
    { label: 'עם מנות מתנה', value: 'withGiftDishes' }
  ];
  readonly weekDays = ['א׳', 'ב׳', 'ג׳', 'ד׳', 'ה׳', 'ו׳', 'ש׳'];

  readonly eventSequenceColors = ['orange', 'green', 'purple', 'sky', 'red'];
  readonly dishwareTypeOptions = [
    { label: 'כלים אמיתיים', value: 'כלים אמיתיים' },
    { label: 'חד פעמי', value: 'חד פעמי' }
  ];
  readonly deliveryChecklist = [
    { label: 'לבדוק מקרר', key: 'checkRefrigerator' },
    { label: 'לבדוק מקפיא', key: 'checkFreezer' },
    { label: 'לבדוק פלטה', key: 'checkHotPlate' },
    { label: 'לחבר גז', key: 'connectGas' },
    { label: 'להכניס למקרר', key: 'putInRefrigerator' },
    { label: 'להכניס למקפיא', key: 'putInFreezer' },
    { label: 'לשים על פלטה', key: 'putOnHotPlate' },
    { label: 'לספור ארגזים', key: 'countBoxes' },
    { label: 'לבדוק שתיה', key: 'checkDrinks' },
    { label: 'לבדוק לחמניות', key: 'checkRolls' }
  ];

  events: Event[] = [];
  filteredEvents: Event[] = [];
  calendarCells: (CalendarDay | null)[] = [];
  calendarEvents: Event[] = [];
  selectedFilter: EventFilterKey = 'all';
  eventSearchTerm = '';
  selectedStatusFilter: EventStatus | 'all' = 'all';
  selectedCategoryFilter = 'all';
  selectedMenuFilter = 'all';
  selectedTimeFilter: EventTimeFilter = 'all';
  selectedDishFilter: EventDishFilter = 'all';
  viewMode: CalendarViewMode = 'gregorian';
  pageLayout: 'list-first' | 'calendar-first' = 'list-first';
  currentMonth = new Date();
  currentHebrewMonth: HebrewDateParts = (() => {
    const now = toHebrewParts(new Date());
    return { day: 1, month: now.month, year: now.year };
  })();
  calendarRange: CalendarRange = this.buildGregorianRange(new Date());
  loadingCalendar = false;
  loadingList = true;

  detailVisible = false;
  selectedEvent: Event | null = null;

  /** Dishes of the open event, for the equipment list's "open the dish" links. */
  get equipmentDishes(): { id: number; name: string }[] {
    return (this.selectedEvent?.dishes || []).filter(d => d.dishName).map(d => ({ id: d.dishId, name: d.dishName! }));
  }
  selectedStatus: EventStatus | null = null;
  activeDetailTab: EventDetailTab = 'overview';
  statusLocked = false;
  statusUpdating = false;
  calculationSummary: EventCalculationSummary | null = null;
  calculationLoading = false;
  manualCalculationTools: ManualCalculationToolRow[] = [];
  manualToolsSaving = false;
  manualToolsSaved = false;
  private manualToolsTimer?: ReturnType<typeof setTimeout>;
  private manualToolsSavedTimer?: ReturnType<typeof setTimeout>;
  availableTools: ApiTool[] = [];
  rollProducts: ApiProduct[] = [];
  aidProducts: ApiProduct[] = [];
  extraProducts: ExtraProduct[] = [];
  installmentOptions = [1];

  // Event form state
  eventFormVisible = false;
  eventFormMode: 'create' | 'edit' = 'create';
  eventFormSubmitting = false;
  eventFormTab: 'basic' | 'contacts' | 'delivery' = 'basic';
  readonly driverStageKeys = ['driver_stage_1', 'driver_stage_2', 'driver_stage_3', 'driver_stage_4', 'driver_stage_5'];
  /** Red outline on missing required fields after a save attempt. */
  eventFormShowErrors = false;
  private eventFormSnapshot = '';
  /** The event as the edit form loaded it, and what saving it unchanged would send. */
  private eventFormLoaded: { event: Event; payload: EventCreate } | null = null;
  pricePreview: EventPricePreview | null = null;
  pricePreviewLoading = false;
  private readonly pricePreview$ = new Subject<void>();
  /** Time picker suggestions (07:00–23:30); free text is still allowed. */
  readonly timeSuggestions = Array.from({ length: 34 }, (_, i) => {
    const minutes = 7 * 60 + i * 30;
    return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`;
  });

  /** Field icons: ⚠ warn, ⓘ info, 👁 where it is printed (user 2026-11-30). */
  readonly formHints: Record<string, FieldHint[]> = {
    name: [
      { type: 'info', text: 'שם האירוע נשמר כ"קטגוריה + שם משפחה" (למשל "בר מצווה כהן").' },
      { type: 'print', text: 'מודפס בכותרת של כל המסמכים: הוראות הגשה למלצרים, רשימת אריזה, דף מוביל הלוך וחזור.' },
    ],
    category: [{ type: 'info', text: 'חלק משם האירוע, ומשמש לסינון ברשימת האירועים.' }],
    status: [{ type: 'info', text: 'אירוע חדש נשמר תמיד כטיוטה, ומאשרים אותו אחרי בחירת המנות.' }],
    date: [
      { type: 'info', text: 'אירוע מאושר שתאריכו עבר עובר אוטומטית ל"הסתיים", והמלאי יורד.' },
      { type: 'print', text: 'התאריך הלועזי והעברי מודפסים בכל המסמכים.' },
    ],
    notes: [{ type: 'print', text: 'מודפס בהוראות ההגשה למלצרים, בפרק "הערות מיוחדות לאירוע".' }],
    owners: [
      { type: 'info', text: 'אפשר לשמור בעל אירוע גם בלי שם (למשל רק טלפון). כרטיס ריק לגמרי לא נשמר.' },
      { type: 'print', text: 'שם וטלפון מודפסים בהוראות ההגשה, ברשימת האריזה ובדף מוביל הלוך.' },
    ],
    onsiteContact: [
      { type: 'info', text: 'אפשר לבחור מבעלי האירוע ברשימה.' },
      { type: 'print', text: 'מודפס בהוראות ההגשה, ברשימת האריזה ובדף מוביל הלוך.' },
    ],
    hallOwner: [{ type: 'print', text: 'מודפס בכל המסמכים, כולל דף מוביל חזור.' }],
    hallOwnerPhone: [{ type: 'print', text: 'מודפס בהוראות ההגשה, ברשימת האריזה ובדף מוביל הלוך.' }],
    venue: [{ type: 'print', text: 'מודפס בכל המסמכים, כולל דף מוביל חזור.' }],
    access: [{ type: 'print', text: 'מודפס בדף מוביל הלוך, בפרק "גישה ופריקה".' }],
    boxes: [
      { type: 'info', text: 'שורה בלי סוג ארגז לא נשמרת.' },
      { type: 'print', text: 'מודפס ברשימת האריזה ובדף מוביל הלוך (עם עמודה "נספר בפועל" וסה"כ).' },
    ],
    deliveryNotes: [{ type: 'print', text: 'מודפס בדף מוביל הלוך, בפרק "הערות למשלוח".' }],
    trayTablecloths: [
      { type: 'info', text: 'כמה מפות יוצאות לאירוע המגשים. אפשר לשנות כאן את המספר, ואם מוחקים אותו חוזר המספר הרגיל.' },
      { type: 'print', text: 'מודפס ברשימת האריזה (פרק המפות). באירוע מאושר הכמויות מתעדכנות, והמחיר לא.' },
    ],
    tableclothSplit: [
      { type: 'info', text: 'בוחרים את סוג השולחנות העיקרי באירוע, וכל המפות יוצאות מהסוג הזה. אם יש גם שולחנות מסוג אחר: "מתוך הסה"כ" מוריד אותם מהסוג העיקרי, "בנוסף" מוסיף אותם מעל הסה"כ (למשל שולחן מזרח). נשמר אוטומטית.' },
      { type: 'print', text: 'מודפס ברשימת האריזה (פרק המפות) ומופיע בחישובי הכמויות. באירוע מאושר הכמויות מתעדכנות, והמחיר לא.' },
    ],
    checks: [
      { type: 'info', text: 'בדיקות שנוספות רק לאירוע הזה, מעבר להוראות הקבועות (שלבים 1–5 והוראות חזור, בתיבות הטקסט בלשונית הזו).' },
      { type: 'print', text: 'מודפס בדף מוביל הלוך, בפרק "בדיקות מיוחדות לאירוע הזה".' },
    ],
  };
  dateInputMode: DateInputMode = 'gregorian';
  hebrewMonthOptions = buildHebrewMonthOptions(this.currentHebrewMonth.year);
  hebrewYearOptions = this.buildHebrewYearOptions(this.currentHebrewMonth.year);
  hebrewDayOptions = this.buildHebrewDayOptions(1, this.currentHebrewMonth.year);

  // Go to Date dialog state
  goToDateDialogVisible = false;
  goToDateValue: string = '';

  // טעינת תבניות תפריט
  menuTemplates: MenuTemplate[] = [];
  loadingMenuTemplates = false;
  eventCategories: string[] = [];
  loadingEventCategories = false;
  deliveryNoteTemplates: DeliveryNoteTemplate[] = [];
  eventForm!: EventFormModel;

  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly router: Router,
    private readonly route: ActivatedRoute,
    private readonly eventService: ApiEventService,
    private readonly productService: ApiProductService,
    private readonly lookupService: ApiLookupService,
    private readonly menuService: ApiMenuService,
    private readonly toolService: ApiToolService,
    private readonly messageService: MessageService,
    private readonly confirmationService: ConfirmationService
  ) {
    this.eventForm = this.buildDefaultFormModel();
  }

  ngOnInit(): void {
    this.tableclothSave$.pipe(debounceTime(600), takeUntil(this.destroy$)).subscribe(() => this.saveCalculationSettings());
    // Event form summary bar: server-calculated estimate (hard rule: UI never computes prices).
    this.pricePreview$.pipe(
      debounceTime(300),
      switchMap(() => {
        const form = this.eventForm;
        if (!form?.menuType) {
          return of(null);
        }
        this.pricePreviewLoading = true;
        return this.eventService.previewEventPrice({
          event_id: this.eventFormMode === 'edit' ? form.id : undefined,
          menu_type: form.menuType,
          guest_count: form.guestCount || 0,
          is_real_dishes: !!form.isRealDishes,
        }).pipe(catchError(() => of(null)));
      }),
      takeUntil(this.destroy$)
    ).subscribe(preview => {
      this.pricePreview = preview;
      this.pricePreviewLoading = false;
    });
    this.loadMenuTemplates();
    this.loadEventCategories();
    this.loadDeliveryNoteTemplates();
    this.loadDriverTexts();
    this.loadToolsForManualRows();
    this.loadRollProducts();
    this.loadAidProducts();
    this.refreshHebrewSelectors(this.currentHebrewMonth.year);

    this.loadEvents();
    this.updateCalendarRange();
    
    // בדיקה אם יש query param לפתיחת פופאפ אירוע
    this.route.queryParams
      .pipe(takeUntil(this.destroy$))
      .subscribe(params => {
        if (params['openEvent']) {
          const eventId = +params['openEvent'];
          this.openEventById(eventId);
          // ניקוי הפרמטר מה-URL
          this.router.navigate([], {
            relativeTo: this.route,
            queryParams: {},
            replaceUrl: true
          });
        } else if (params['createEvent']) {
          this.openCreateForm();
          // ניקוי הפרמטר מה-URL
          this.router.navigate([], {
            relativeTo: this.route,
            queryParams: {},
            replaceUrl: true
          });
        }
      });
  }

  loadEvents(): void {
    this.loadingList = true;
    this.eventService.getEvents()
      .pipe(
        takeUntil(this.destroy$),
        map((response: any) => response.items || []),
        map((apiEvents: ApiEvent[]) => apiEvents.map(mapApiEventToEvent))
      )
      .subscribe({
        next: (events: Event[]) => {
          this.events = this.normalizeEventSequences(events);
          this.loadingList = false;
          this.applyFilter();
          this.syncCalendarWithSnapshot();
        },
        error: (error: any) => {
          console.error('Error loading events:', error);
          this.loadingList = false;
        }
      });
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  changeMonth(step: number): void {
    if (this.viewMode === 'gregorian') {
      const nextMonth = new Date(this.currentMonth);
      nextMonth.setMonth(this.currentMonth.getMonth() + step, 1);
      this.currentMonth = nextMonth;
    } else {
      this.currentHebrewMonth = shiftHebrewMonth(this.currentHebrewMonth, step);
    }
    this.updateCalendarRange();
    this.syncCalendarWithSnapshot();
  }

  goToToday(): void {
    const now = new Date();
    if (this.viewMode === 'gregorian') {
      this.currentMonth = new Date(now.getFullYear(), now.getMonth(), 1);
    } else {
      const nowHebrew = toHebrewParts(now);
      this.currentHebrewMonth = { day: 1, month: nowHebrew.month, year: nowHebrew.year };
    }
    this.updateCalendarRange();
    this.syncCalendarWithSnapshot();
  }

  // Go to Date dialog methods
  openGoToDateDialog(): void {
    this.goToDateValue = '';
    this.goToDateDialogVisible = true;
  }

  closeGoToDateDialog(): void {
    this.goToDateDialogVisible = false;
    this.goToDateValue = '';
  }

  goToDate(): void {
    if (!this.goToDateValue) {
      return;
    }

    const parts = this.goToDateValue.split('/');
    if (parts.length !== 3) {
      this.messageService.add({ severity: 'error', summary: 'שגיאה', detail: 'פורמט תאריך שגוי. השתמש/י ב-DD/MM/YYYY' });
      return;
    }
    const day = parseInt(parts[0], 10);
    const month = parseInt(parts[1], 10) - 1;
    const year = parseInt(parts[2], 10);
    const targetDate = new Date(year, month, day);
    if (isNaN(targetDate.getTime()) || targetDate.getDate() !== day) {
      this.messageService.add({ severity: 'error', summary: 'שגיאה', detail: 'תאריך לא תקין' });
      return;
    }
    
    if (this.viewMode === 'gregorian') {
      this.currentMonth = new Date(targetDate.getFullYear(), targetDate.getMonth(), 1);
    } else {
      const hebrewParts = toHebrewParts(targetDate);
      this.currentHebrewMonth = { day: 1, month: hebrewParts.month, year: hebrewParts.year };
    }
    
    this.updateCalendarRange();
    this.syncCalendarWithSnapshot();
    this.closeGoToDateDialog();
    
    this.messageService.add({
      severity: 'info',
      summary: 'ניווט',
      detail: `עברת לחודש ${this.calendarTitle}`
    });
  }

  onViewModeChange(mode: CalendarViewMode): void {
    this.viewMode = mode;
    if (mode === 'gregorian') {
      this.currentMonth = new Date();
    } else {
      const nowHebrew = toHebrewParts(new Date());
      this.currentHebrewMonth = { day: 1, month: nowHebrew.month, year: nowHebrew.year };
    }
    this.updateCalendarRange();
    this.syncCalendarWithSnapshot();
  }

  setFilter(filter: EventFilterKey): void {
    this.selectedFilter = filter;
    this.applyFilter();
  }

  get statusFilterOptions(): { label: string; value: EventStatus | 'all' }[] {
    return [
      { label: 'כל הסטטוסים', value: 'all' },
      ...this.statusOptions
    ];
  }

  get selectedStatusOptions(): { label: string; value: EventStatus }[] {
    const current = this.selectedEvent?.status;
    if (!current) {
      return this.statusOptions;
    }
    const allowed = new Set<EventStatus>([current, ...(EVENT_STATUS_TRANSITIONS[current] || [])]);
    return this.statusOptions.filter(option => allowed.has(option.value));
  }

  get eventFormStatusOptions(): { label: string; value: EventStatus }[] {
    if (this.eventFormMode === 'create') {
      // New events are always drafts; approve after choosing dishes (user 2026-11-30).
      return this.statusOptions.filter(option => option.value === 'טיוטה');
    }

    const current = this.events.find(event => event.id === this.eventForm?.id)?.status || this.eventForm?.status;
    if (!current) {
      return this.statusOptions;
    }
    const allowed = new Set<EventStatus>([current, ...(EVENT_STATUS_TRANSITIONS[current] || [])]);
    return this.statusOptions.filter(option => allowed.has(option.value));
  }

  get categoryFilterOptions(): { label: string; value: string }[] {
    return this.buildTextFilterOptions(
      'כל הקטגוריות',
      this.events.map(event => event.eventCategory).filter(Boolean) as string[]
    );
  }

  get menuFilterOptions(): { label: string; value: string }[] {
    return this.buildTextFilterOptions(
      'כל התפריטים',
      this.events.map(event => event.menuType).filter(Boolean) as string[]
    );
  }

  onEventFiltersChange(): void {
    this.applyFilter();
  }

  clearEventFilters(): void {
    this.eventSearchTerm = '';
    this.selectedStatusFilter = 'all';
    this.selectedCategoryFilter = 'all';
    this.selectedMenuFilter = 'all';
    this.selectedTimeFilter = 'all';
    this.selectedDishFilter = 'all';
    this.selectedFilter = 'all';
    this.applyFilter();
  }

  hasActiveEventFilters(): boolean {
    return !!(
      this.eventSearchTerm.trim() ||
      this.selectedStatusFilter !== 'all' ||
      this.selectedCategoryFilter !== 'all' ||
      this.selectedMenuFilter !== 'all' ||
      this.selectedTimeFilter !== 'all' ||
      this.selectedDishFilter !== 'all' ||
      this.selectedFilter !== 'all'
    );
  }

  openEventDetails(event: Event): void {
    this.selectedEvent = event;
    this.selectedStatus = event.status;
    this.activeDetailTab = 'overview';
    this.statusLocked = false; // For now, allow all status modifications
    this.openEditForm(event, false);
    this.activeDetailTab = 'overview';
    this.detailVisible = true;
    this.loadCalculationSummary(event.id);
  }

  loadCalculationSummary(eventId: number): void {
    this.calculationLoading = true;
    this.calculationSummary = null;
    this.eventService.getCalculationSummary(eventId)
      .pipe(take(1), takeUntil(this.destroy$))
      .subscribe({
        next: summary => {
          this.prepareCalculationSummary(summary);
          this.calculationLoading = false;
        },
        error: error => {
          console.error('Error loading event calculations:', error);
          this.calculationSummary = null;
          this.calculationLoading = false;
        }
      });
  }

  getTableclothRequirement() {
    return this.calculationSummary?.tool_requirements.find(row => row.source_type === 'tablecloths' && !(row.details as Record<string, unknown> | undefined)?.['extra']);
  }

  /** Event name = event type + family name (e.g. "בר מצווה כהן"); stored composed so PDFs/dashboard match. */
  eventDisplayName(name: string | undefined, category: string | undefined): string {
    const family = this.familyFromEventName(name, category);
    const type = (category || '').trim();
    return [type, family].filter(Boolean).join(' ');
  }

  /** Strips the event-type prefix from a stored name, leaving the family name for the form. */
  familyFromEventName(name: string | undefined, category: string | undefined): string {
    const full = (name || '').trim();
    const type = (category || '').trim();
    return type && full.startsWith(type + ' ') ? full.slice(type.length + 1).trim() : full;
  }

  private composedEventName(): string {
    return this.eventDisplayName(this.eventForm.name, this.eventForm.eventCategory);
  }

  /** Caterer: the event contact can be chosen from the event owners. */
  pickContactFromOwner(index: string): void {
    const owner = this.eventForm.owners[Number(index)];
    if (!owner || index === '') return;
    this.eventForm.onsiteContactName = owner.name || '';
    this.eventForm.onsiteContactPhone = owner.phone || '';
  }

  /** Table shapes used by the tablecloth calculation (settings.table_shape). */
  readonly tableShapeOptions = [
    { label: 'מלבן', value: 'rectangle' },
    { label: 'מרובע', value: 'square' },
    { label: 'עגול', value: 'round' },
  ];
  readonly tableclothModeOptions = [
    { label: 'מתוך הסה"כ', value: 'replace' },
    { label: 'בנוסף', value: 'add' },
  ];

  /** Tablecloth save once after the clicks/typing stop (not on every +/- click). */
  private readonly tableclothSave$ = new Subject<void>();

  saveTableclothExtras(): void {
    this.tableclothSave$.next();
  }

  /**
   * Rows of other table types (user 2026-11-30): the main type (table_shape) gets the computed total;
   * each row is "replace" (taken out of the main type) or "add" (on top). The server does the math.
   * Older events stored {rectangle, square, extra}; shown here as rows (same meaning, server reads both).
   */
  getTableclothRows(): TableclothRow[] {
    const split = this.calculationSummary?.settings?.tablecloth_split as { rows?: TableclothRow[] } | null | undefined;
    return split?.rows || [];
  }

  /** Called when the summary loads: older {rectangle, square, extra} becomes rows (same meaning). */
  private normalizeTableclothSplit(settings: EventCalculationSummary['settings']): void {
    if (!settings) return;
    const split = (settings.tablecloth_split || {}) as Record<string, any>;
    if (Array.isArray(split['rows'])) return;
    const main = settings.table_shape || 'rectangle';
    const rows: TableclothRow[] = ['rectangle', 'square']
      .filter(key => key !== main && Number(split[key] || 0) > 0)
      .map(key => ({ shape: key, quantity: Number(split[key]), mode: 'replace' as const }));
    for (const extra of split['extra'] || []) {
      rows.push({ shape: main, quantity: Number(extra.quantity || 0), mode: 'add', name: extra.name || '' });
    }
    settings.tablecloth_split = { rows };
  }

  addTableclothRow(): void {
    const settings = this.calculationSummary?.settings;
    if (!settings) return;
    const main = settings.table_shape || 'rectangle';
    const other = this.tableShapeOptions.find(option => option.value !== main)!.value;
    settings.tablecloth_split = { rows: [...this.getTableclothRows(), { shape: other, quantity: 1, mode: 'replace' }] };
    this.tableclothSave$.next();
  }

  removeTableclothRow(index: number): void {
    this.getTableclothRows().splice(index, 1);
    this.tableclothSave$.next();
  }

  onMainTableShapeChange(): void {
    this.tableclothSave$.next();
  }

  /** Server result per table type (e.g. 8 מלבן · 4 מרובע). */
  getTableclothResult(): { name: string; quantity: number }[] {
    return (this.calculationSummary?.tool_requirements || [])
      .filter(row => row.source_type === 'tablecloths')
      .map(row => ({ name: row.name, quantity: Number(row.quantity || 0) }));
  }

  getTableclothGrandTotal(): number {
    return this.getTableclothResult().reduce((sum, row) => sum + row.quantity, 0);
  }

  /** סה"כ מפות לפי החישוב (מנות + ספייר) – מהשרת. */
  getTableclothRequiredTotal(): number {
    const row = this.getTableclothRequirement();
    const details = (row?.details || {}) as Record<string, number>;
    return Number(details['base_quantity'] || 0) + Number(details['spare_quantity'] || 0) || Number(row?.quantity || 0);
  }

  /** Tray menu: the number of tablecloths is typed, not calculated from the guests (user 2026-12-27). */
  isTrayTablecloths(): boolean {
    return !!(this.getTableclothRequirement()?.details as Record<string, unknown> | undefined)?.['tray'];
  }

  /** An emptied field goes back to the number of the menu, or to the Settings default. */
  onTrayTableclothsChange(quantity: number | null): void {
    const settings = this.calculationSummary?.settings;
    if (!settings) return;
    settings.tray_tablecloths = quantity;
    this.tableclothSave$.next();
  }

  addSeatingSide(): void {
    this.eventForm.seatingSides.push({ side: '', places: null, arrangement: '' });
  }

  removeSeatingSide(index: number): void {
    this.eventForm.seatingSides.splice(index, 1);
  }

  recalculateSelectedEvent(): void {
    if (!this.selectedEvent) return;
    this.calculationLoading = true;
    this.eventService.recalculateEvent(this.selectedEvent.id)
      .pipe(take(1), takeUntil(this.destroy$))
      .subscribe({
        next: summary => {
          this.prepareCalculationSummary(summary);
          this.calculationLoading = false;
        },
        error: () => {
          this.calculationLoading = false;
          this.messageService.add({ severity: 'error', summary: 'שגיאה', detail: 'חישוב האירוע נכשל' });
        }
      });
  }

  saveCalculationSettings(): void {
    const settings = this.calculationSummary?.settings;
    if (!this.selectedEvent || !settings) return;
    this.calculationLoading = true;
    this.eventService.updateCalculationSettings(this.selectedEvent.id, settings)
      .pipe(take(1), takeUntil(this.destroy$))
      .subscribe({
        next: summary => {
          this.prepareCalculationSummary(summary);
          this.calculationLoading = false;
          const approvedNote = (summary.warnings || []).find(w => w.startsWith('האירוע מאושר'));
          this.messageService.add(approvedNote
            ? { severity: 'warn', summary: 'נשמר', detail: approvedNote, life: 6000 }
            : { severity: 'success', summary: 'נשמר', detail: 'הגדרות החישוב עודכנו' });
        },
        error: () => {
          this.calculationLoading = false;
          this.messageService.add({ severity: 'error', summary: 'שגיאה', detail: 'שמירת הגדרות החישוב נכשלה' });
        }
      });
  }

  onDrinkTypeChange(type: string, enabled: boolean): void {
    const settings = this.calculationSummary?.settings;
    if (!settings) return;

    settings.drink_types ??= {};
    settings.drink_types[type] = enabled;
    this.saveCalculationSettings();
  }

  // ── quantities typed in this event instead of the computed ones (user 2026-12-27) ──

  /** value empty = back to the calculation. */
  typeQuantity(key: string | null | undefined, value: string | number | null): void {
    const settings = this.calculationSummary?.settings;
    if (!settings || !key) return;
    const quantity = value === null || value === '' ? null : Math.max(0, Number(value));
    if (key.startsWith('dish:')) {
      settings.dish_order_quantities = { ...(settings.dish_order_quantities || {}), [key.slice(5)]: quantity };
    } else {
      settings.quantity_overrides = { ...(settings.quantity_overrides || {}), [key]: quantity };
    }
    this.saveCalculationSettings();
  }

  isTyped(row: CalculationRequirement): boolean {
    return row.computed_quantity != null || (row.details as Record<string, unknown> | undefined)?.['order_source'] === 'typed';
  }

  /** Without it every check rebuilds the inputs, and their ngModel starts another check, endlessly. */
  trackByKey = (_: number, row: { key: string }) => row.key;
  trackByLabel = (_: number, row: { label: string }) => row.label;

  countRows(summary: EventCalculationSummary) {
    const typed = summary.settings?.quantity_overrides || {};
    return [
      { key: 'waiters', label: 'מלצרים', value: summary.waiter_count, computed: summary.computed_waiter_count,
        formula: summary.waiter_formula_label, typed: typed['waiters'] != null },
      { key: 'tables', label: 'שולחנות', value: summary.table_count, computed: summary.computed_table_count,
        formula: summary.table_formula_label, typed: typed['tables'] != null },
    ];
  }

  fixedItemGroups(summary: EventCalculationSummary): { label: string; text: string }[] {
    const labels = { spare: 'ספייר', waiter_event: 'כלי מלצר לאירוע', waiter_each: 'כלי מלצר לכל מלצר' } as const;
    return Object.entries(labels).map(([key, label]) => ({
      label, text: (summary.fixed_items || []).filter(item => item.group === key).map(item => `${item.name} ${item.quantity}`).join(', '),
    })).filter(group => group.text);
  }

  addExtraProduct(): void {
    this.extraProducts.push({ product_id: null, name: '', quantity: 1, unit: 'יחידות', notes: '' });
  }

  onExtraProductChange(row: ExtraProduct): void {
    const product = this.aidProducts.find(item => item.id === row.product_id);
    if (!product) return;
    row.name = product.name;
    row.unit = product.unit;
    this.saveExtraProducts();
  }

  removeExtraProduct(index: number): void {
    const [removed] = this.extraProducts.splice(index, 1);
    if (removed.name) this.saveExtraProducts();
  }

  /** A row without a product yet is not saved. */
  saveExtraProducts(changed?: ExtraProduct): void {
    const settings = this.calculationSummary?.settings;
    if (!settings || (changed && !changed.name)) return;
    settings.extra_products = this.extraProducts.filter(row => row.name).map(row => ({ ...row, quantity: Math.max(0, Number(row.quantity) || 0) }));
    this.saveCalculationSettings();
  }

  /** Anything from the stock can be added to an event: bags, covers, gloves. */
  private loadAidProducts(): void {
    this.productService.getProducts({ limit: 200 }).pipe(take(1), takeUntil(this.destroy$)).subscribe({
      next: page => { this.aidProducts = page.items || []; },
      error: () => { this.aidProducts = []; },
    });
  }

  private prepareCalculationSummary(summary: EventCalculationSummary): void {
    this.calculationSummary = summary; // the amounts of the kinds of rolls are read from it below
    this.normalizeTableclothSplit(summary.settings);
    if (summary.settings) {
      summary.settings.drink_types ??= {};
      summary.settings.roll_splits ||= [];
      summary.settings.event_tool_set_items ||= [];
      this.oldToolSet = summary.settings.event_tool_set_items.length > 0;
      summary.settings.roll_splits.forEach(split => this.normalizeRollSplit(split));
      this.syncAllRollSplitQuantities(summary.settings.roll_splits);
    }
    this.extraProducts = (summary.settings?.extra_products || []).map(row => ({ ...row }));
    this.installmentOptions = Array.from({ length: Math.max(1, summary.max_installments || 1) }, (_, i) => i + 1);
    this.manualCalculationTools = summary.tool_requirements
      .filter(row => row.source_type === 'manual_tool')
      .map(row => ({ tool_id: row.tool_id, name: row.name, quantity: row.quantity, is_reusable: row.is_reusable }));
  }

  private loadRollProducts(): void {
    this.productService.getProducts({ search: 'לחמ', limit: 200 })
      .pipe(take(1), takeUntil(this.destroy$))
      .subscribe({
        next: response => {
          this.rollProducts = (response.items || [])
            .filter(product => this.isRollProduct(product))
            .sort((a, b) => a.name.localeCompare(b.name, 'he'));
          this.calculationSummary?.settings?.roll_splits?.forEach(split => this.normalizeRollSplit(split));
        },
        error: error => {
          console.error('Error loading roll products:', error);
          this.rollProducts = [];
        }
      });
  }

  private isRollProduct(product: ApiProduct): boolean {
    const name = product.name || '';
    return name.includes('לחמניה') || name.includes('לחמנית') || name.includes('לחמניות');
  }

  private normalizeRollSplit(split: RollSplit): void {
    split.source = split.source || (split.product_id ? 'product' : 'manual');
    if (split.product_id) {
      const product = this.getRollProductById(split.product_id);
      if (product) {
        split.name = product.name;
        split.price_per_unit = product.price_per_unit ?? split.price_per_unit ?? 0;
      }
    }
    split.price_per_unit ??= 0;
  }

  private loadToolsForManualRows(): void {
    this.toolService.getAllTools()
      .pipe(take(1), takeUntil(this.destroy$))
      .subscribe({
        next: tools => {
          this.availableTools = tools || [];
        },
        error: error => {
          console.error('Error loading tools for manual rows:', error);
          this.availableTools = [];
        }
      });
  }

  addRollSplit(): void {
    const splits = this.calculationSummary?.settings?.roll_splits;
    if (!splits) return;

    const usedPercent = splits.reduce((sum, split) => sum + Number(split.percent || 0), 0);
    const percent = Math.max(0, this.roundRollPercent(100 - usedPercent));
    const quantity = Math.max(0, this.getRollTotal() - this.getRollSplitQuantityTotal());
    splits.push({ name: '', percent, quantity, source: 'product', product_id: null, price_per_unit: 0 });
  }

  removeRollSplit(index: number): void {
    this.calculationSummary?.settings?.roll_splits?.splice(index, 1);
  }

  getRollTotal(): number {
    // The amount of the menu; the kinds chosen in the event may add up to more than it.
    const rows = this.calculationSummary?.product_requirements?.filter(row => row.source_type === 'rolls') || [];
    return Number(rows[0]?.details?.['total'] ?? rows.reduce((sum, row) => sum + Number(row.quantity || 0), 0));
  }

  getRollFormula(): string {
    return this.calculationSummary?.product_requirements.find(row => row.source_type === 'rolls')?.formula_label || '';
  }

  getRollSplitQuantityTotal(): number {
    return this.calculationSummary?.settings?.roll_splits
      ?.reduce((sum, split) => sum + Number(split.quantity || 0), 0) || 0;
  }

  getRollPercentTotal(): number {
    return this.roundRollPercent((this.calculationSummary?.settings?.roll_splits || []).reduce((sum, split) => sum + Number(split.percent || 0), 0));
  }

  hasInvalidRollSplits(): boolean {
    const splits = this.calculationSummary?.settings?.roll_splits || [];
    if (splits.length && this.getRollPercentTotal() < 100) return true;
    return splits.some(split => {
      const source = split.source || (split.product_id ? 'product' : 'manual');
      if (source === 'product') {
        return !split.product_id;
      }
      return !String(split.name || '').trim() || Number(split.price_per_unit || 0) <= 0;
    });
  }

  onRollSplitPercentChange(split: RollSplit): void {
    const total = this.getRollTotal();
    const percent = Number(split.percent || 0);
    split.quantity = total > 0 ? Math.round(total * percent / 100) : 0;
  }

  onRollSplitQuantityChange(split: RollSplit): void {
    const total = this.getRollTotal();
    const quantity = Number(split.quantity || 0);
    split.percent = total > 0 ? this.roundRollPercent(quantity / total * 100) : 0;
  }

  onRollSplitSourceChange(split: RollSplit, source: 'product' | 'manual'): void {
    split.source = source;
    if (source === 'product') {
      split.name = '';
      split.product_id = null;
      split.price_per_unit = 0;
      return;
    }
    split.product_id = null;
    split.name = '';
    split.price_per_unit = split.price_per_unit ?? 0;
  }

  onRollProductChange(split: RollSplit, productId: number | null): void {
    split.product_id = productId;
    const product = productId ? this.getRollProductById(productId) : null;
    split.name = product?.name || '';
    split.price_per_unit = product?.price_per_unit ?? 0;
    split.source = 'product';
  }

  getRollProductById(productId: number | null | undefined): ApiProduct | null {
    if (!productId) return null;
    return this.rollProducts.find(product => product.id === productId) || null;
  }

  private syncAllRollSplitQuantities(splits: RollSplit[]): void {
    splits.forEach(split => this.onRollSplitPercentChange(split));
  }

  private roundRollPercent(value: number): number {
    return Math.round(value * 100) / 100;
  }

  /** The event has a set of tools of the old kind, which replaces the menu's set. */
  oldToolSet = false;

  dropOldToolSet(): void {
    this.calculationSummary!.settings!.event_tool_set_items = [];
    this.saveCalculationSettings();
  }

  /** Portions for each guest of a sweet table or a tray event; empty = the number of Settings. */
  setPortions(value: string | null): void {
    this.calculationSummary!.settings!.portions_per_guest = Number(value) > 0 ? Number(value) : null;
    this.saveCalculationSettings();
  }

  /** Another table setting for this event only; null = back to the menu's. */
  saveTableSetting(choice: EventTableSetting | null): void {
    this.calculationSummary!.settings!.table_setting = choice;
    this.saveCalculationSettings();
  }

  addEventToolSetItem(): void {
    this.calculationSummary?.settings?.event_tool_set_items?.push({
      tool_id: null,
      quantity_per_guest: 1,
      is_reusable: false
    });
  }

  removeEventToolSetItem(index: number): void {
    this.calculationSummary?.settings?.event_tool_set_items?.splice(index, 1);
  }

  onEventToolSetToolChange(item: EventToolSetItem): void {
    const tool = this.availableTools.find(row => row.id === item.tool_id);
    if (!tool) {
      item.tool_id = null;
      return;
    }
  }

  getEventToolSetCalculatedQuantity(item: EventToolSetItem): number {
    const guests = this.selectedEvent?.guestCount || 1;
    return Math.ceil(guests * Number(item.quantity_per_guest || 0));
  }

  addManualTool(): void {
    this.manualCalculationTools.push({ tool_id: null, name: '', quantity: 1, is_reusable: false });
  }

  removeManualTool(index: number): void {
    this.manualCalculationTools.splice(index, 1);
    this.autosaveManualTools(true);
  }

  onManualToolSelectionChange(row: ManualCalculationToolRow): void {
    const tool = this.availableTools.find(item => item.id === row.tool_id);
    if (!tool) {
      row.tool_id = null;
      row.name = '';
    } else {
      row.name = tool.name;
      // A real (returning) tool comes back after the event; a disposable one does not.
      row.is_reusable = tool.sub_category !== 'חד פעמי' && tool.sub_category !== 'DISPOSABLE';
    }
    this.autosaveManualTools(true);
  }

  /** Extra tools save by themselves (user 2026-12-09); a row with no tool and no name is not sent yet. */
  autosaveManualTools(now = false): void {
    clearTimeout(this.manualToolsTimer);
    this.manualToolsTimer = setTimeout(() => this.saveManualTools(), now ? 0 : 700);
  }

  saveManualTools(): void {
    if (!this.selectedEvent) return;
    if (this.manualToolsSaving) { this.autosaveManualTools(); return; }
    const rows = this.manualCalculationTools.filter(row => row.tool_id || row.name?.trim());
    this.manualToolsSaving = true;
    this.manualToolsSaved = false;
    this.eventService.updateManualTools(this.selectedEvent.id, rows)
      .pipe(take(1), takeUntil(this.destroy$))
      .subscribe({
        next: summary => {
          // Refresh the totals only; the rows being edited stay as they are.
          const editing = this.manualCalculationTools;
          this.prepareCalculationSummary(summary);
          this.manualCalculationTools = editing;
          this.manualToolsSaving = false;
          this.manualToolsSaved = true;
          clearTimeout(this.manualToolsSavedTimer);
          this.manualToolsSavedTimer = setTimeout(() => this.manualToolsSaved = false, 2500);
        },
        error: () => {
          this.manualToolsSaving = false;
          this.messageService.add({ severity: 'error', summary: 'הכלים הנוספים לא נשמרו' });
        }
      });
  }

  /**
   * פתיחת פופאפ של אירוע לפי מזהה
   * משמש כאשר חוזרים מדף המנות
   */
  openEventById(eventId: number): void {
    // קודם מנסים למצוא באירועים שכבר נטענו
    const existingEvent = this.events.find(e => e.id === eventId);
    if (existingEvent) {
      this.openEventDetails(existingEvent);
      return;
    }
    
    // אם לא מצאנו, טוענים מהשרת
    this.eventService.getEvent(eventId)
      .pipe(
        take(1),
        map(mapApiEventToEvent),
        catchError(error => {
          console.error('Error loading event:', error);
          this.messageService.add({
            severity: 'error',
            summary: 'שגיאה',
            detail: 'טעינת פרטי האירוע נכשלה'
          });
          return EMPTY;
        })
      )
      .subscribe((event: Event) => {
        this.openEventDetails(event);
      });
  }

  closeDialog(): void {
    this.detailVisible = false;
    this.selectedEvent = null;
    this.selectedStatus = null;
    this.statusLocked = false;
    this.statusUpdating = false;
  }

  get timeHints(): FieldHint[] {
    const time = (this.eventForm?.eventTime || '').trim();
    const match = /^(\d{1,2})(?::(\d{2}))?$/.exec(time);
    const parsable = !time || (!!match && Number(match[1]) <= 23 && Number(match[2] || 0) <= 59);
    return [
      { type: 'info', text: 'אפשר לבחור שעה מהרשימה או לכתוב טקסט חופשי. שעה בפורמט 18:00 קובעת את סדר האירועים באותו יום.' },
      ...(parsable ? [] : [{ type: 'warn' as const, text: 'זו לא שעה בפורמט 18:00, ולכן היא לא נלקחת בחשבון בסדר האירועים ביום.' }]),
      { type: 'print', text: 'מודפס בכל המסמכים.' },
    ];
  }

  get menuHints(): FieldHint[] {
    const remove = this.pricePreview?.dishes_to_remove || 0;
    return [
      { type: 'info', text: 'קובע את המחיר לסועד, את תוספת הכלים האמיתיים, את כשרות המנות, את מינימום האורחים ואת המנות שאפשר לבחור.' },
      ...(remove ? [{ type: 'warn' as const, text: `החלפת התפריט תמחק את ${remove} המנות שנבחרו מהתפריט הקודם.` }] : []),
      { type: 'print', text: 'מודפס בכל המסמכים.' },
    ];
  }

  get guestHints(): FieldHint[] {
    const preview = this.pricePreview;
    return [
      { type: 'info', text: `המחיר וכל הכמויות (מנות, שתייה, לחמניות, מפות, כלים) מחושבים לפי מספר האורחים.${preview?.min_guests ? ` מינימום לתפריט הזה: ${preview.min_guests}.` : ''}` },
      ...(preview?.below_minimum ? [{ type: 'warn' as const, text: `מתחת למינימום של התפריט (${preview.min_guests} אורחים). אפשר לשמור.` }] : []),
      { type: 'print', text: 'מודפס בהוראות ההגשה וברשימת האריזה (סועדים).' },
    ];
  }

  get dishwareHints(): FieldHint[] {
    return [
      { type: 'info', text: 'כלים אמיתיים: תוספת מחיר לסועד לפי התפריט, וסטים של כלים אמיתיים שמשוריינים כשהאירוע מאושר. חד פעמי: בלי תוספת.' },
      { type: 'print', text: 'מודפס בהוראות ההגשה, ברשימת האריזה ובדף מוביל הלוך.' },
    ];
  }

  /** Table shapes already used by the calculations (מלבן / עגול / מרובע). */
  readonly seatingArrangementOptions = ['מלבן', 'ארוכים', 'מרובע', 'מזרח', 'ח׳', 'עגול'];
  /** JSON of the seating rows the form filled in itself; while unchanged they follow the guest count. */
  private lastAutoSeating: string | null = null;

  arrangementOptionsFor(value: string | null | undefined): string[] {
    return value && !this.seatingArrangementOptions.includes(value)
      ? [...this.seatingArrangementOptions, value] // keep an older free-text value selectable
      : this.seatingArrangementOptions;
  }

  isSweetMenu(menuType: string | undefined): boolean {
    return this.menuTemplates.find(t => t.name === menuType)?.calculation_kind === 'sweet';
  }

  private isTrayMenu(menuType: string | undefined): boolean {
    return !!this.menuTemplates.find(t => t.name === menuType)?.is_tray_menu;
  }

  /**
   * User 2026-11-30: non-tray menus start with נשים = half the guests, גברים = half, מזרח empty (מלבן).
   * Only rows the form filled itself are updated/cleared; rows the user edited are never touched.
   */
  private applySeatingDefaults(): void {
    const form = this.eventForm;
    if (!form) return;
    const isAuto = this.lastAutoSeating !== null && JSON.stringify(form.seatingSides) === this.lastAutoSeating;
    if (this.isTrayMenu(form.menuType)) {
      if (isAuto) {
        form.seatingSides = [];
        this.lastAutoSeating = null;
      }
      return;
    }
    if (form.seatingSides.length && !isAuto) return;
    const guests = Math.max(0, Number(form.guestCount) || 0);
    const women = Math.ceil(guests / 2);
    form.seatingSides = [
      { side: 'נשים', places: women || null, arrangement: '' },
      { side: 'גברים', places: guests - women || null, arrangement: '' },
      { side: 'מזרח', places: null, arrangement: 'מלבן' },
    ];
    this.lastAutoSeating = JSON.stringify(form.seatingSides);
  }

  onGuestCountChange(): void {
    this.applySeatingDefaults();
    this.requestPricePreview();
  }

  onMenuChange(): void {
    this.applySeatingDefaults();
    this.requestPricePreview();
  }

  get seatingPlacesTotal(): number {
    return (this.eventForm?.seatingSides || []).reduce((sum, side) => sum + (Number(side.places) || 0), 0);
  }

  get seatingMismatch(): boolean {
    const total = this.seatingPlacesTotal;
    return total > 0 && total !== (this.eventForm?.guestCount || 0);
  }

  /** Item 25: scale the typed places to the new guest count, keeping their proportions and the exact sum. */
  fitSeatingToGuests(): void {
    const guests = this.eventForm?.guestCount || 0;
    const total = this.seatingPlacesTotal;
    if (!guests || !total) return;
    const sides = this.eventForm.seatingSides.filter(side => Number(side.places) > 0);
    const exact = sides.map(side => (Number(side.places) * guests) / total);
    sides.forEach((side, i) => (side.places = Math.floor(exact[i])));
    let left = guests - sides.reduce((sum, side) => sum + Number(side.places), 0);
    const byRemainder = sides.map((_, i) => i).sort((a, b) => (exact[b] % 1) - (exact[a] % 1));
    for (const i of byRemainder) {
      if (left-- <= 0) break;
      sides[i].places = Number(sides[i].places) + 1;
    }
  }

  get seatingHints(): FieldHint[] {
    const total = this.seatingPlacesTotal;
    const guests = this.eventForm?.guestCount || 0;
    return [
      { type: 'info', text: 'החלוקה מתחילה בחצי נשים וחצי גברים, ואפשר לשנות אותה.' },
      ...(total && total !== guests ? [{ type: 'warn' as const, text: `סה"כ המקומות (${total}) שונה ממספר האורחים (${guests}).` }] : []),
      { type: 'print', text: 'מודפס בהוראות ההגשה למלצרים.' },
    ];
  }

  get summaryHints(): FieldHint[] {
    return [
      { type: 'info', text: 'מחיר משוער לפי התפריט, מספר האורחים וסוג הכלים, כולל שדרוגים, מגשים ועמלת אשראי.' },
      ...(this.pricePreview?.warnings || []).map(text => ({ type: 'warn' as const, text })),
    ];
  }

  requestPricePreview(): void {
    this.pricePreview$.next();
  }

  missingRequiredFields(): string[] {
    const form = this.eventForm;
    if (!form) return [];
    const missing: string[] = [];
    if (!form.name?.trim()) missing.push('שם משפחה');
    if (!form.eventCategory?.trim()) missing.push('סוג השמחה');
    if (!form.eventDate || !form.hebrewParts?.day) missing.push('תאריך');
    if (!form.menuType) missing.push('תפריט');
    if (!(form.guestCount > 0)) missing.push('מספר אורחים');
    return missing;
  }

  fieldInvalid(field: 'name' | 'category' | 'date' | 'menu' | 'guests'): boolean {
    if (!this.eventFormShowErrors) return false;
    const labels = { name: 'שם משפחה', category: 'סוג השמחה', date: 'תאריך', menu: 'תפריט', guests: 'מספר אורחים' };
    return this.missingRequiredFields().includes(labels[field]);
  }

  private resetEventFormUiState(): void {
    this.eventMenuCategory = this.menuCategoryOf(this.eventForm?.menuType)?.category_key ?? null;
    this.lastAutoSeating = null;
    this.applySeatingDefaults();
    this.eventFormTab = 'basic';
    this.eventFormShowErrors = false;
    this.pricePreview = null;
    this.eventFormSnapshot = JSON.stringify(this.eventForm);
    this.requestPricePreview();
  }

  /** A form is on screen (its own dialog, or the edit tab of the details) with changes that were not saved. */
  hasUnsavedChanges(): boolean {
    const open = this.eventFormVisible || (this.detailVisible && this.eventFormMode === 'edit');
    return open && !!this.eventForm && JSON.stringify(this.eventForm) !== this.eventFormSnapshot;
  }

  /** Asks before throwing away unsaved changes; answers true at once when there are none. */
  confirmLeave(): Observable<boolean> {
    if (!this.hasUnsavedChanges()) return of(true);
    return new Observable<boolean>(observer => {
      const answer = (leave: boolean) => { observer.next(leave); observer.complete(); };
      this.confirmationService.confirm({
        header: 'שינויים שלא נשמרו',
        message: 'יש בטופס שינויים שלא נשמרו. לסגור בלי לשמור?',
        icon: 'pi pi-exclamation-triangle',
        acceptLabel: 'סגירה בלי שמירה',
        rejectLabel: 'חזרה לטופס',
        accept: () => answer(true),
        reject: () => answer(false),
      });
    });
  }

  /** Refresh or closing the browser tab: the browser shows its own question. */
  @HostListener('window:beforeunload', ['$event'])
  onBeforeUnload(event: BeforeUnloadEvent): void {
    if (this.hasUnsavedChanges()) event.preventDefault();
  }

  /** X / ביטול. */
  requestCloseEventForm(): void {
    if (this.eventFormSubmitting) return;
    this.confirmLeave().subscribe(leave => { if (leave) this.cancelEventForm(); });
  }

  /** X, Esc or a click outside the details dialog, whose edit tab may hold unsaved changes. */
  onDetailVisibleChange(visible: boolean): void {
    if (visible) return;
    this.confirmLeave().subscribe(leave => { if (leave) this.closeDialog(); });
  }

  openCreateForm(defaultDate?: Date): void {
    this.eventFormMode = 'create';
    this.dateInputMode = 'gregorian';
    this.eventForm = this.buildDefaultFormModel(defaultDate);
    this.refreshHebrewSelectors(this.eventForm.hebrewParts.year);
    this.resetEventFormUiState();
    this.eventFormVisible = true;
  }

  openEditForm(event: Event, showDialog = true): void {
    if (this.detailVisible && showDialog) {
      this.closeDialog();
    }
    const eventDate = this.toDate(event.date);
    const hebrewParts = toHebrewParts(eventDate);
    this.eventFormMode = 'edit';
    this.dateInputMode = 'gregorian';
    
    // המרת בעלי אירוע
    let owners: EventOwner[] = [];
    if (event.owners && event.owners.length > 0) {
      owners = event.owners.map(o => ({
        name: o.name || '',
        phone: o.phone || '',
        email: o.email || ''
      }));
    }
    if (owners.length === 0) {
      owners = [{ name: '', phone: '', email: '' }];
    }
    const dishwareType = event.dishwareType || (event.isRealDishes ? this.dishwareTypeOptions[0].value : this.dishwareTypeOptions[1].value);
    const isRealDishes = dishwareType === this.dishwareTypeOptions[0].value;
    
    this.eventForm = {
      id: event.id,
      name: this.familyFromEventName(event.name, event.eventCategory),
      eventCategory: event.eventCategory || '',
      guestCount: event.guestCount,
      menuType: event.menuType,
      status: event.status,
      notes: event.notes,
      eventDate: this.startOfDay(eventDate),
      eventTime: event.eventTime || '',
      hebrewParts,
      hebrewLabel: renderHebrewLabelFromParts(hebrewParts),
      
      // מיקום
      address: event.address || '',
      city: event.city || '',
      
      // כלים
      isRealDishes,
      
      // בעלי אירוע דינמיים
      owners: owners,
      venueName: event.venueName || '',
      floor: event.floor,
      hasElevator: !!event.hasElevator,
      accessCode: event.accessCode || '',
      onsiteContactName: event.onsiteContactName || '',
      onsiteContactPhone: event.onsiteContactPhone || '',
      hallOwnerName: event.hallOwnerName || '',
      hallOwnerPhone: event.hallOwnerPhone || '',
      seatingSides: (event.seatingSides || []).map(side => ({ ...side })),
      hasNearbyParking: !!event.hasNearbyParking,
      hasBackEntrance: !!event.hasBackEntrance,
      requiresCarts: !!event.requiresCarts,
      accessNotes: event.accessNotes || '',
      dishwareType,
      deliveryContentsNotes: event.deliveryContentsNotes || '',
      lastMinuteItems: event.lastMinuteItems || '',
      equipmentDropoffLocation: event.equipmentDropoffLocation || '',
      checkRefrigerator: !!event.checkRefrigerator,
      checkFreezer: !!event.checkFreezer,
      checkHotPlate: !!event.checkHotPlate,
      connectGas: !!event.connectGas,
      putInRefrigerator: !!event.putInRefrigerator,
      putInFreezer: !!event.putInFreezer,
      putOnHotPlate: !!event.putOnHotPlate,
      countBoxes: !!event.countBoxes,
      checkDrinks: !!event.checkDrinks,
      checkRolls: !!event.checkRolls,
      deliverySpecialNotes: event.deliverySpecialNotes || '',
      selectedDeliveryNoteTemplateIds: event.selectedDeliveryNoteTemplateIds || [],
      earlierDeliveryNotes: event.deliveryNotes || [],
      driverTexts: { ...(event.driverTexts || {}) },
      boxes: event.boxes?.length
        ? event.boxes.map(box => ({ boxType: box.boxType, quantity: box.quantity, notes: box.notes || '' }))
        : [{ boxType: '', quantity: 1, notes: '' }]
    };
    this.refreshHebrewSelectors(hebrewParts.year);
    this.resetEventFormUiState();
    this.eventFormLoaded = { event, payload: this.buildEventPayload() };
    if (showDialog) {
      this.eventFormVisible = true;
    }
  }

  closeEventForm(): void {
    if (this.eventFormSubmitting) {
      return;
    }
    this.eventFormVisible = false;
    this.eventForm = this.buildDefaultFormModel();
    this.eventFormSnapshot = JSON.stringify(this.eventForm);
  }

  cancelEventForm(): void {
    if (this.detailVisible && this.eventFormMode === 'edit' && this.selectedEvent) {
      this.openEditForm(this.selectedEvent, false);
      this.activeDetailTab = 'overview';
      return;
    }
    this.closeEventForm();
  }

  startCreateEventForDate(date: Date, domEvent?: MouseEvent): void {
    domEvent?.stopPropagation();
    this.openCreateForm(date);
  }

  onGregorianDateChange(value: Date | null): void {
    if (!value) {
      return;
    }
    const normalized = this.startOfDay(value);
    const hebrewParts = toHebrewParts(normalized);
    this.eventForm.eventDate = normalized;
    this.eventForm.hebrewParts = hebrewParts;
    this.eventForm.hebrewLabel = renderHebrewLabelFromParts(hebrewParts);
    this.refreshHebrewSelectors(hebrewParts.year);
  }

  onDishwareTypeChange(value: string): void {
    this.eventForm.dishwareType = value;
    this.eventForm.isRealDishes = value === this.dishwareTypeOptions[0].value;
    this.requestPricePreview();
  }

  onHebrewPartChange(): void {
    const sanitized = sanitizeHebrewParts(this.eventForm.hebrewParts, this.eventForm.hebrewParts.year);
    const gregorian = hebrewPartsToGregorian(sanitized);
    this.eventForm.hebrewParts = sanitized;
    this.eventForm.eventDate = this.startOfDay(gregorian);
    this.eventForm.hebrewLabel = renderHebrewLabelFromParts(sanitized);
    this.refreshHebrewSelectors(sanitized.year);
  }

  /** The delete dialog also asks about stock that already went down for the event. */
  deleteAsksForStock = false;
  returnStockOnDelete = true;

  deleteEvent(event: Event, origin: 'list' | 'details'): void {
    const otherMeals = (event.meals?.length || 0) > 1 ? ' רק הסעודה הזאת תימחק, ושאר הסעודות יישארו.' : '';
    const taken = !!event.stockDeductedAt;
    this.returnStockOnDelete = taken;
    this.deleteAsksForStock = taken;
    this.confirmationService.confirm({
      header: 'מחיקת אירוע',
      message: `האם למחוק את האירוע "${event.name}"?${otherMeals}`,
      icon: 'pi pi-trash',
      acceptLabel: 'מחק',
      rejectLabel: 'ביטול',
      acceptButtonStyleClass: 'p-button-danger',
      reject: () => { this.deleteAsksForStock = false; },
      accept: () => {
        this.deleteAsksForStock = false;
        this.eventService.deleteEvent(event.id, taken && this.returnStockOnDelete).subscribe({
          next: () => {
            // Remove from local array
            this.events = this.events.filter(e => e.id !== event.id);
            this.applyFilter();
            this.syncCalendarWithSnapshot();
            this.loadEvents();
            
            if (origin === 'details') {
              this.closeDialog();
            }
            this.messageService.add({
              severity: 'success',
              summary: 'אירוע נמחק',
              detail: `${event.name} הוסר מהמערכת${taken && this.returnStockOnDelete ? ', והמלאי שלו הוחזר' : ''}`
            });
          },
          error: (error: any) => {
            this.messageService.add({
              severity: 'error',
              summary: 'שגיאה',
              detail: apiErrorMessage(error, 'מחיקת האירוע נכשלה')
            });
          }
        });
      }
    });
  }

  /** Business warnings from the server are shown, never blocking (user decisions 2026-11-23). */
  private showBusinessWarnings(warnings: string[] | undefined): void {
    for (const detail of warnings || []) {
      this.messageService.add({ severity: 'warn', summary: 'שימי לב', detail, life: 8000 });
    }
  }

  private sensitiveChangesConfirmed = false;

  /** Returns true when the save may continue now; otherwise asks first and re-runs `retry`. */
  private confirmSensitiveChanges(retry: () => void): boolean {
    if (this.sensitiveChangesConfirmed || this.eventFormMode === 'create' || !this.eventForm.id) {
      this.sensitiveChangesConfirmed = false;
      return true;
    }
    const original = this.events.find(e => e.id === this.eventForm.id);
    if (!original) return true;
    const messages: string[] = [];
    if (original.menuType !== this.eventForm.menuType && (original.dishes?.length || 0) > 0) {
      messages.push(`החלפת התפריט תמחק את ${original.dishes!.length} המנות שנבחרו מהתפריט הקודם.`);
    }
    const coreChanged = original.guestCount !== this.eventForm.guestCount
      || original.menuType !== this.eventForm.menuType
      || !!original.isRealDishes !== !!this.eventForm.isRealDishes;
    if (original.status === 'מאושר' && coreChanged) {
      messages.push('האירוע מאושר. הכמויות יעודכנו, והמחיר יישאר כפי שאושר.');
    }
    if (this.eventForm.status && this.eventForm.status !== original.status) {
      messages.push(this.statusChangeMessage(original.status, this.eventForm.status));
    }
    if (!messages.length) return true;
    const ask = (extra: string[]) => this.confirmationService.confirm({
      header: 'אישור שינוי',
      message: [...messages, ...extra].join('<br>'),
      acceptLabel: 'המשך',
      rejectLabel: 'ביטול',
      accept: () => { this.sensitiveChangesConfirmed = true; retry(); },
    });
    if (this.eventForm.status === 'מאושר' && original.status !== 'מאושר') {
      this.approvalCheckLines(original.id).subscribe(ask);
    } else {
      ask([]);
    }
    return false;
  }

  /** Items 3, 4, 15 (user 2026-12-10): before approving, show what is missing and whether stock
   *  is taken right away. Warnings only — the caterer decides. */
  private approvalCheckLines(eventId: number): Observable<string[]> {
    const esc = (t: unknown) => String(t ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]!));
    const num = (n: number) => Number((n ?? 0).toFixed(2)).toString();
    return this.eventService.getApprovalCheck(eventId).pipe(
      map(check => {
        const lines: string[] = [];
        for (const m of check.timing_messages) lines.push(`<b>⚠ ${esc(m)}</b>`);
        if (check.tool_shortages.length) {
          lines.push('<b>חסרים כלים לתאריך:</b>');
          for (const t of check.tool_shortages) {
            lines.push(`• ${esc(t.name)} (${esc(t.kind)}): צריך ${num(t.needed)}, זמין ${num(t.available)}, חסר ${num(t.shortage)}`);
          }
        }
        if (check.food_shortages.length) {
          lines.push('<b>חסר במלאי (לקנייה):</b>');
          for (const f of check.food_shortages.slice(0, 15)) {
            lines.push(`• ${esc(f.name)}: חסר ${num(f.shortage)} ${esc(f.unit)}`);
          }
          if (check.food_shortages.length > 15) lines.push(`ועוד ${check.food_shortages.length - 15} פריטים (ברשימת הקניות).`);
        }
        for (const q of check.quota_warnings || []) lines.push(`<b>⚠ ${esc(q)}</b>`);
        if (check.dishes_without_recipe.length) {
          lines.push(`מנות בלי מתכון (לא נבדקו ולא יורידו מלאי): ${check.dishes_without_recipe.map(esc).join(', ')}`);
        }
        if (check.stock_rule) lines.push(`<small>${esc(check.stock_rule)}.</small>`);
        return lines.length ? ['', ...lines] : [];
      }),
      catchError(() => of(['', 'לא הצלחתי לבדוק חוסרים לפני האישור.']))
    );
  }

  private statusChangeMessage(from: string, to: string): string {
    switch (to) {
      case 'מאושר': return `שינוי סטטוס ל"מאושר": המחירים והכמויות נקבעים, והכלים נשמרים לתאריך הזה.`;
      case 'הסתיים': return `שינוי סטטוס ל"הסתיים": המלאי יירד לפי האירוע, והכלים יתפנו לאירועים אחרים. אחרי זה אי אפשר לערוך את האירוע.`;
      case 'בוטל': return `ביטול האירוע: שריוני הכלים ישתחררו.`;
      case 'טיוטה': return from === 'מאושר'
        ? `החזרה לטיוטה: המחירים והכמויות יחושבו מחדש, והכלים כבר לא יישמרו לתאריך הזה.`
        : `שינוי סטטוס ל"טיוטה".`;
      default: return `שינוי סטטוס ל"${to}".`;
    }
  }

  submitEventForm(): void {
    this.saveEventForm(false);
  }

  submitAndNavigateToDishes(): void {
    this.saveEventForm(true);
  }

  /** Owners with any detail are kept; a nameless owner (phone/email only) is allowed (user 2026-11-30). */
  private buildOwnersPayload() {
    return this.eventForm.owners
      .filter(o => o.name?.trim() || o.phone?.trim() || o.email?.trim())
      .map((o, i) => ({
        name: o.name?.trim() || '',
        phone: o.phone?.trim() || null,
        email: o.email?.trim() || null,
        order: i
      }));
  }

  private upsertEventLocally(saved: Event): void {
    const exists = this.events.some(e => e.id === saved.id);
    this.events = this.normalizeEventSequences(
      exists ? this.events.map(e => (e.id === saved.id ? saved : e)) : [saved, ...this.events]
    );
    this.applyFilter();
    this.syncCalendarWithSnapshot();
    this.loadEvents();
  }

  private saveEventForm(goToDishes: boolean): void {
    if (this.eventFormSubmitting) return;
    const missing = this.missingRequiredFields();
    if (missing.length) {
      this.eventFormShowErrors = true;
      this.eventFormTab = 'basic';
      this.messageService.add({ severity: 'warn', summary: 'חסר מידע', detail: `יש למלא: ${missing.join(', ')}` });
      return;
    }
    if (!this.confirmSensitiveChanges(() => this.saveEventForm(goToDishes))) return;

    this.eventFormSubmitting = true;
    const payload = this.buildEventPayload();
    if (this.eventFormMode === 'create') {
      this.sendEventForm(this.eventService.createEvent(payload), true, goToDishes);
    } else {
      this.updateChangedFields(payload, goToDishes);
    }
  }

  private buildEventPayload(): EventCreate {
    const isCreate = this.eventFormMode === 'create';
    const owners = this.buildOwnersPayload();
    return {
      name: this.composedEventName(),
      event_category: this.eventForm.eventCategory,
      menu_type: this.eventForm.menuType,
      date: this.formatDateForAPI(this.eventForm.eventDate),
      event_time: this.eventForm.eventTime?.trim() || null,
      guest_count: this.eventForm.guestCount,
      notes: this.eventForm.notes,
      address: this.eventForm.address || null,
      city: this.eventForm.city || null,
      owners: isCreate ? (owners.length ? owners : undefined) : owners,
      ...this.buildDeliveryPayload() // includes is_real_dishes + dishware_type
    };
  }

  /**
   * Sends only what was changed in this form, so a save never puts back old values over what another
   * window saved meanwhile. A field that both changed is asked about first (user 2026-12-27).
   */
  private updateChangedFields(payload: EventCreate, goToDishes: boolean): void {
    const loaded = this.eventFormLoaded!;
    const mine = (Object.keys(payload) as (keyof EventCreate)[]).filter(key => !sameValue(payload[key], loaded.payload[key]));
    const statusChanged = this.eventForm.status !== loaded.event.status;

    this.eventService.getEvent(loaded.event.id).pipe(take(1)).subscribe({
      next: fresh => {
        const before = loaded.event.source;
        const theirs = (key: keyof ApiEvent) => !!before && !sameValue(before[key], fresh[key]);
        // The proposed seating of an event that has none is shown as filled in, so it is saved too.
        if (payload.seating_sides?.length && !fresh.seating_sides?.length && !theirs('seating_sides') && !mine.includes('seating_sides')) {
          mine.push('seating_sides');
        }
        const clashes = [
          ...mine.filter(key => theirs(key as keyof ApiEvent) && !sameValue(payload[key], fresh[key as keyof ApiEvent])),
          ...(statusChanged && theirs('status') && fresh.status !== this.eventForm.status ? ['status'] : []),
        ];
        const send = () => {
          const changes: EventUpdate = { expected_updated_at: fresh.updated_at };
          mine.forEach(key => ((changes as Record<string, unknown>)[key] = payload[key]));
          this.sendEventForm(mine.length ? this.eventService.updateEvent(fresh.id, changes) : of(fresh), false, goToDishes,
            statusChanged ? this.eventForm.status : null);
        };
        if (!clashes.length) {
          send();
          return;
        }
        const fields = [...new Set(clashes.map(key => EVENT_FIELD_LABELS[key] || 'פרטים נוספים'))];
        this.confirmationService.confirm({
          header: 'האירוע השתנה בחלון אחר',
          message: `מאז שהטופס נפתח נשמרו באירוע ערכים אחרים, גם בשדות ששינית כאן: ${fields.join(', ')}. לשמור את מה שכתוב כאן במקומם?`,
          icon: 'pi pi-exclamation-triangle',
          acceptLabel: 'לשמור את מה שכאן',
          rejectLabel: 'חזרה לטופס',
          accept: send,
          reject: () => (this.eventFormSubmitting = false),
        });
      },
      error: (error: any) => {
        this.eventFormSubmitting = false;
        this.messageService.add({ severity: 'error', summary: 'האירוע לא נשמר', detail: this.extractErrorMessage(error), life: 9000 });
      },
    });
  }

  private sendEventForm(save$: Observable<ApiEvent>, isCreate: boolean, goToDishes: boolean, wantedStatus: string | null = null): void {
    save$.pipe(
      take(1),
      tap(apiEvent => this.showBusinessWarnings(apiEvent.warnings)),
      map(mapApiEventToEvent),
      // Status is a separate call; if it fails the details are still saved — say so explicitly.
      switchMap((saved: Event) => wantedStatus && wantedStatus !== saved.status
        ? this.eventService.updateEventStatus(saved.id, { status: wantedStatus as any }).pipe(
            map(mapApiEventToEvent),
            catchError(error => {
              this.messageService.add({
                severity: 'error', summary: 'הפרטים נשמרו, הסטטוס לא שונה',
                detail: this.extractErrorMessage(error), life: 8000
              });
              return of(saved);
            }))
        : of(saved))
    ).subscribe({
      next: (saved: Event) => {
        this.upsertEventLocally(saved);
        this.messageService.add({
          severity: 'success',
          summary: isCreate ? 'אירוע נוצר' : 'אירוע עודכן',
          detail: `${saved.name} ${isCreate ? 'נוסף ללוח' : 'נשמר בהצלחה'}${goToDishes ? ' - עובר להוספת מנות או כלים' : ''}`
        });
        this.eventFormSubmitting = false;
        this.closeEventForm();
        if (goToDishes) {
          this.navigateToAddDishes(saved);
        } else if (!isCreate) {
          this.openEventDetails(saved);
        }
      },
      error: (error: any) => {
        this.messageService.add({
          severity: 'error',
          summary: isCreate ? 'שגיאה ביצירת אירוע' : 'שגיאה בעדכון אירוע',
          detail: this.extractErrorMessage(error),
          life: 9000
        });
        this.eventFormSubmitting = false;
      }
    });
  }

  confirmStatusChange(): void {
    if (!this.selectedEvent || !this.selectedStatus || !this.isStatusChanged() || this.statusLocked) {
      return;
    }

    const ask = (extra: string[]) => this.confirmationService.confirm({
      header: 'אישור עדכון',
      message: [`האם לעדכן את סטטוס האירוע ל"${this.selectedStatus}"?`, ...extra].join('<br>'),
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'עדכן',
      rejectLabel: 'ביטול',
      rejectButtonStyleClass: 'p-button-secondary p-button-outlined',
      accept: () => this.persistStatusChange(),
      reject: () => { this.selectedStatus = this.selectedEvent?.status ?? null; }
    });
    if (this.selectedStatus === 'מאושר') {
      this.approvalCheckLines(this.selectedEvent.id).subscribe(ask);
    } else {
      ask([]);
    }
  }

  onStatusQuickUpdate(): void {
    if (this.statusLocked) return;
    if (this.selectedStatus === 'מאושר' || this.selectedStatus === 'הסתיים') {
      this.confirmStatusChange();  // approval check / stock is taken: always ask
      return;
    }
    this.persistStatusChange();
  }

  /** Item 18: give back / take again an event's stock (e.g. after fixing a recipe). */
  stockBusy = false;

  canRestoreStock(event: Event | null): boolean {
    return !!event?.stockDeductedAt;
  }

  canDeductStock(event: Event | null): boolean {
    return !!event && !event.stockDeductedAt && (event.status === 'מאושר' || event.status === 'הסתיים');
  }

  /** Up to date, or changed after its stock went down (user 2026-12-27). */
  isStockOutdated(event: Event | null): boolean {
    return !!event?.stockDifference?.length;
  }

  stockDifferenceText(row: { name: string; amount: number; unit: string }): string {
    const amount = Math.abs(row.amount).toLocaleString('he-IL', { maximumFractionDigits: 2 });
    return `${row.name}: ${row.amount > 0 ? 'יירדו עוד' : 'יחזרו למלאי'} ${amount} ${row.unit}`;
  }

  confirmStockAction(kind: 'restore' | 'deduct' | 'update'): void {
    const event = this.selectedEvent;
    if (!event) return;
    const texts = {
      restore: { header: 'החזרת מלאי', accept: 'החזר מלאי', message: 'כל מה שירד מהמלאי בשביל האירוע הזה יחזור למלאי. אפשר להוריד שוב אחר כך.' },
      deduct: { header: 'הורדת מלאי', accept: 'הורד מלאי', message: 'המלאי של האירוע יירד עכשיו, לפי המנות והמתכונים כפי שהם כרגע.' },
      update: { header: 'עדכון המלאי', accept: 'עדכון המלאי', message: 'רק ההפרש שמופיע כאן יירד מהמלאי או יחזור אליו. מה שכבר ירד לא יירד שוב.' },
    }[kind];
    this.confirmationService.confirm({
      header: texts.header,
      message: texts.message,
      icon: 'pi pi-box',
      acceptLabel: texts.accept,
      rejectLabel: 'ביטול',
      accept: () => {
        this.stockBusy = true;
        const call$ = kind === 'restore' ? this.eventService.restoreStock(event.id)
          : kind === 'deduct' ? this.eventService.deductStock(event.id) : this.eventService.updateStock(event.id);
        call$.pipe(
          take(1),
          switchMap(res => this.eventService.getEvent(event.id).pipe(map(api => ({ res, updated: mapApiEventToEvent(api) }))))
        ).subscribe({
          next: ({ res, updated }) => {
            this.stockBusy = false;
            this.selectedEvent = updated;
            this.upsertEventLocally(updated);
            this.messageService.add({ severity: 'success', summary: res.message, detail: updated.name });
          },
          error: (error: any) => {
            this.stockBusy = false;
            this.messageService.add({ severity: 'error', summary: 'שגיאה', detail: this.extractErrorMessage(error) });
          }
        });
      }
    });
  }

  isStatusChanged(): boolean {
    return !!(
      this.selectedEvent &&
      this.selectedStatus &&
      this.selectedEvent.status !== this.selectedStatus
    );
  }

  getStatusSeverity(status: EventStatus): 'success' | 'info' | 'warn' | 'danger' | 'secondary' | 'contrast' | null {
    const severity = EVENT_STATUS_DISPLAY[status]?.severity;
    if (!severity) {
      return null;
    }

    return severity === 'warning' ? 'warn' : severity as any;
  }

  getStatusIcon(status: EventStatus): string {
    return EVENT_STATUS_DISPLAY[status]?.icon || 'pi pi-info-circle';
  }

  getStatusLabel(status: EventStatus): string {
    return EVENT_STATUS_DISPLAY[status]?.label || status;
  }

  getStatusClass(status: EventStatus): string {
    return `status-${EVENT_STATUS_DISPLAY[status]?.class || 'info'}`;
  }

  hasMultipleEventsOnDay(event: Event): boolean {
    return this.events.filter(other => this.isSameDay(other.date, this.toDate(event.date))).length > 1;
  }

  getEventSequenceLabel(event: Event): string {
    return `אירוע #${event.daySequenceNumber || 1}`;
  }

  getEventSequenceColorClass(event: Event): string {
    if (!this.hasMultipleEventsOnDay(event)) {
      return '';
    }
    return `event-sequence-${event.daySequenceColor || 'default'}`;
  }

  getHebrewDayDisplay(day: number): string {
    return hebrewDayToLetters(day);
  }

  trackCell(index: number, cell: CalendarDay | null): string | number {
    if (!cell) {
      return `empty-${index}`;
    }
    return `${cell.date.getTime()}-${cell.events.length}`;
  }

  readonly documents: { kind: EventDocumentKind; label: string; icon: string; needsDishes: boolean; excel?: boolean }[] = [
    { kind: 'waiter', label: 'דף למלצר', icon: 'pi pi-user', needsDishes: true },
    { kind: 'packing', label: 'רשימת אריזה', icon: 'pi pi-box', needsDishes: true },
    { kind: 'shopping', label: 'רשימת קניות', icon: 'pi pi-shopping-cart', needsDishes: true, excel: true },
    { kind: 'delivery', label: 'דף מוביל הלוך', icon: 'pi pi-truck', needsDishes: false },
    { kind: 'return', label: 'דף מוביל חזור', icon: 'pi pi-replay', needsDishes: false },
    { kind: 'summary', label: 'סיכום אירוע', icon: 'pi pi-check-square', needsDishes: false },
  ];

  get documentOptions() { return this.eventService.documentOptions; }

  openDocument(event: Event, kind: EventDocumentKind, format: DocumentFormat): void {
    if (!event?.id) return;
    const open = () => this.eventService.openDocument(event.id, kind, format);
    if (kind !== 'delivery') {
      open();
      return;
    }

    const missing: string[] = [];
    if (!event.venueName) missing.push('שם האולם/המקום');
    if (!event.address || !event.city) missing.push('כתובת מלאה');
    if (!event.eventTime) missing.push('שעת האירוע');
    if (!event.onsiteContactPhone && !event.hallOwnerPhone && !event.owners?.some(owner => owner.phone)) {
      missing.push('טלפון איש קשר');
    }
    if (!event.equipmentDropoffLocation) missing.push('מיקום הפריקה');
    if (!event.dishwareType) missing.push('סוג הכלים');

    if (missing.length === 0) {
      open();
      return;
    }

    this.confirmationService.confirm({
      header: 'פרטים חסרים בדף המשלוח',
      message: `חסרים: ${missing.join(', ')}. להפיק את הדף בכל זאת?`,
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'הפק בכל זאת',
      rejectLabel: 'חזור לעריכת האירוע',
      accept: open,
      reject: () => this.openEditForm(event)
    });
  }

  /**
   * ניווט לדף הוספת מנות או כלים
   */
  navigateToAddDishes(event: Event): void {
    if (!event?.id) {
      this.messageService.add({
        severity: 'warn',
        summary: 'שגיאה',
        detail: 'לא ניתן להוסיף מנות ללא מזהה אירוע'
      });
      return;
    }
    
    this.confirmLeave().subscribe(leave => {
      if (!leave) return;
      // סגירת הדיאלוג אם פתוח
      if (this.detailVisible) {
        this.closeDialog();
      }
      this.router.navigate(['/events', event.id, 'select-dishes']);
    });
  }

  private persistStatusChange(): void {
    if (!this.selectedEvent || !this.selectedStatus) {
      return;
    }

    const statusUpdate: EventStatusUpdate = {
      status: this.selectedStatus as any
    };

    this.statusUpdating = true;
    this.eventService
      .updateEventStatus(this.selectedEvent.id, statusUpdate)
      .pipe(
        take(1),
        tap(apiEvent => this.showBusinessWarnings(apiEvent.warnings)),
        map(mapApiEventToEvent)
      )
      .subscribe({
        next: (updated: Event) => {
          this.selectedEvent = updated;
          this.selectedStatus = updated.status;
          // Update the event in the main list
          const index = this.events.findIndex(e => e.id === updated.id);
          if (index !== -1) {
            this.events[index] = updated;
            this.events = this.normalizeEventSequences(this.events);
            this.applyFilter();
            this.syncCalendarWithSnapshot();
          }
          this.messageService.add({
            severity: 'success',
            summary: 'סטטוס עודכן',
            detail: `${updated.name} עודכן בהצלחה`
          });
          this.statusUpdating = false;
        },
        error: (error: any) => {
          this.messageService.add({
            severity: 'error',
            summary: 'שגיאה',
            detail: apiErrorMessage(error, 'עדכון סטטוס נכשל')
          });
          this.statusUpdating = false;
        }
      });
  }

  private updateCalendarRange(): void {
    this.calendarRange = this.viewMode === 'gregorian'
      ? this.buildGregorianRange(this.currentMonth)
      : this.buildHebrewRange(this.currentHebrewMonth);
    this.loadCalendarEvents();
  }

  private loadCalendarEvents(): void {
    this.loadingCalendar = true;
    // Use existing events and filter them for the calendar range
    this.calendarEvents = this.events.filter(event => 
      this.isWithinRange(event.date, this.calendarRange)
    );
    this.buildCalendarGrid();
    this.loadingCalendar = false;
  }

  private applyFilter(): void {
    const today = this.startOfToday();
    this.filteredEvents = this.events
      .filter(event => {
        const eventDate = this.toDate(event.date);
        if (!this.matchesQuickFilter(event, eventDate, today)) return false;
        if (!this.matchesSearchFilter(event)) return false;
        if (!this.matchesSelectFilters(event)) return false;
        if (!this.matchesTimeFilter(eventDate, today)) return false;
        if (!this.matchesDishFilter(event)) return false;
        return true;
      })
      .sort((a, b) => this.compareEventsForList(a, b));
  }

  private matchesQuickFilter(event: Event, eventDate: Date, today: Date): boolean {
    switch (this.selectedFilter) {
      case 'past':
        return eventDate < today;
      case 'cancelled':
        return event.status === 'בוטל';
      case 'completed':
        return event.status === 'הסתיים';
      default:
        return true;
    }
  }

  private matchesSearchFilter(event: Event): boolean {
    const query = this.normalizeSearchText(this.eventSearchTerm);
    if (!query) return true;

    const ownersText = (event.owners || [])
      .map(owner => `${owner.name || ''} ${owner.phone || ''} ${owner.email || ''}`)
      .join(' ');

    const searchableText = this.normalizeSearchText([
      event.name,
      event.eventCategory,
      event.menuType,
      event.status,
      event.city,
      event.address,
      event.hebrewDate,
      event.notes,
      ownersText
    ].filter(Boolean).join(' '));

    return searchableText.includes(query);
  }

  private matchesSelectFilters(event: Event): boolean {
    return (
      (this.selectedStatusFilter === 'all' || event.status === this.selectedStatusFilter) &&
      (this.selectedCategoryFilter === 'all' || event.eventCategory === this.selectedCategoryFilter) &&
      (this.selectedMenuFilter === 'all' || event.menuType === this.selectedMenuFilter)
    );
  }

  private matchesTimeFilter(eventDate: Date, today: Date): boolean {
    const day = this.startOfDay(eventDate);
    switch (this.selectedTimeFilter) {
      case 'today':
        return day.getTime() === today.getTime();
      case 'thisWeek':
        return day >= today && day <= this.addDays(today, 7);
      case 'thisMonth':
        return day.getFullYear() === today.getFullYear() && day.getMonth() === today.getMonth();
      case 'upcoming':
        return day >= today;
      case 'past':
        return day < today;
      default:
        return true;
    }
  }

  private matchesDishFilter(event: Event): boolean {
    const dishes = event.dishes || [];
    switch (this.selectedDishFilter) {
      case 'withDishes':
        return dishes.length > 0;
      case 'withoutDishes':
        return dishes.length === 0;
      case 'withGiftDishes':
        return dishes.some(dish => dish.isGift);
      default:
        return true;
    }
  }

  private buildTextFilterOptions(allLabel: string, values: string[]): { label: string; value: string }[] {
    const uniqueValues = Array.from(new Set(values.map(value => value.trim()).filter(Boolean)))
      .sort((a, b) => a.localeCompare(b, 'he'));
    return [
      { label: allLabel, value: 'all' },
      ...uniqueValues.map(value => ({ label: value, value }))
    ];
  }

  private normalizeSearchText(value: string): string {
    return value.toLowerCase().trim().replace(/\s+/g, ' ');
  }

  private addDays(date: Date, days: number): Date {
    const next = new Date(date);
    next.setDate(next.getDate() + days);
    return next;
  }

  private syncCalendarWithSnapshot(): void {
    this.calendarEvents = this.events.filter(event => this.isWithinRange(event.date, this.calendarRange));
    this.buildCalendarGrid();
  }

  private buildCalendarGrid(): void {
    this.calendarCells = this.viewMode === 'gregorian'
      ? this.buildGregorianCalendarGrid()
      : this.buildHebrewCalendarGrid();
  }

  private buildGregorianCalendarGrid(): (CalendarDay | null)[] {
    const start = new Date(this.currentMonth.getFullYear(), this.currentMonth.getMonth(), 1);
    const daysInMonth = new Date(this.currentMonth.getFullYear(), this.currentMonth.getMonth() + 1, 0).getDate();
    const cells: (CalendarDay | null)[] = [];

    // Add empty cells for days before the month starts
    for (let i = 0; i < start.getDay(); i++) {
      cells.push(null);
    }

    // Add calendar days
    for (let day = 1; day <= daysInMonth; day++) {
      const date = new Date(this.currentMonth.getFullYear(), this.currentMonth.getMonth(), day);
      cells.push(this.buildCalendarDay(date));
    }

    this.padCalendarCells(cells);
    return cells;
  }

  private buildHebrewCalendarGrid(): (CalendarDay | null)[] {
    const { month, year } = this.currentHebrewMonth;
    const totalDays = getHebrewMonthLength(month, year);
    const firstDate = hebrewPartsToGregorian({ day: 1, month, year });
    const cells: (CalendarDay | null)[] = [];

    // Add empty cells for days before the month starts
    for (let i = 0; i < firstDate.getDay(); i++) {
      cells.push(null);
    }

    // Add calendar days
    for (let day = 1; day <= totalDays; day++) {
      const date = hebrewPartsToGregorian({ day, month, year });
      const parts = { day, month, year };
      cells.push(this.buildCalendarDay(date, parts));
    }

    this.padCalendarCells(cells);
    return cells;
  }

  private buildCalendarDay(date: Date, hebrewOverride?: HebrewDateParts): CalendarDay {
    const hebrewParts = hebrewOverride ?? toHebrewParts(date);
    return {
      date,
      hebrewDateLabel: renderHebrewLabelFromParts(hebrewParts),
      hebrewDay: hebrewParts.day,
      hebrewMonth: hebrewParts.month,
      hebrewYear: hebrewParts.year,
      isToday: this.isSameDay(date, new Date()),
      isPast: this.isPastDate(date),
      events: this.calendarEvents
        .filter(event => this.isSameDay(event.date, date))
        .sort((a, b) => this.compareEventsByDaySequence(a, b))
    };
  }

  /** Nearest event first; past events come after the coming ones, latest first. */
  private compareEventsForList(a: Event, b: Event): number {
    const today = this.startOfToday().getTime();
    const dayA = this.startOfDay(this.toDate(a.date)).getTime();
    const dayB = this.startOfDay(this.toDate(b.date)).getTime();
    if ((dayA < today) !== (dayB < today)) return dayA < today ? 1 : -1;
    if (dayA !== dayB) return dayA < today ? dayB - dayA : dayA - dayB;

    return this.compareEventsByDaySequence(a, b);
  }

  private compareEventsByDaySequence(a: Event, b: Event): number {
    const sequenceDiff = (a.daySequenceNumber || 999) - (b.daySequenceNumber || 999);
    if (sequenceDiff !== 0) {
      return sequenceDiff;
    }

    return this.getEventSortMinutes(a) - this.getEventSortMinutes(b);
  }

  private getEventSortMinutes(event: Event): number {
    const rawTime = (event.eventTime || '').trim();
    if (rawTime) {
      const [hourText, minuteText = '0'] = rawTime.split(':');
      const hour = Number(hourText);
      const minute = Number(minuteText);
      if (Number.isInteger(hour) && Number.isInteger(minute) && hour >= 0 && hour <= 23 && minute >= 0 && minute <= 59) {
        return hour * 60 + minute;
      }
    }

    const date = this.toDate(event.date);
    return date.getHours() * 60 + date.getMinutes() || 24 * 60;
  }

  private normalizeEventSequences(events: Event[]): Event[] {
    const groups = new Map<string, Event[]>();

    for (const event of events) {
      const key = this.getEventDayKey(event);
      const dayEvents = groups.get(key) || [];
      dayEvents.push(event);
      groups.set(key, dayEvents);
    }

    for (const dayEvents of groups.values()) {
      const hasServerSequences = dayEvents.every(event => event.daySequenceNumber && event.daySequenceColor);
      if (hasServerSequences) {
        continue;
      }

      dayEvents
        .sort((a, b) => this.getEventSortMinutes(a) - this.getEventSortMinutes(b))
        .forEach((event, index) => {
          event.daySequenceNumber = index + 1;
          event.daySequenceColor = this.eventSequenceColors[index] || event.daySequenceColor;
        });
    }

    return events;
  }

  private getEventDayKey(event: Event): string {
    const date = this.toDate(event.date);
    return `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`;
  }

  private padCalendarCells(cells: (CalendarDay | null)[]): void {
    while (cells.length % 7 !== 0) {
      cells.push(null);
    }
  }

  private isSameDay(a: Date | string, b: Date): boolean {
    const dateA = this.toDate(a);
    return (
      dateA.getFullYear() === b.getFullYear() &&
      dateA.getMonth() === b.getMonth() &&
      dateA.getDate() === b.getDate()
    );
  }

  private toDate(value: Date | string): Date {
    if (value instanceof Date) {
      return value;
    }
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? new Date() : parsed;
  }

  private startOfToday(): Date {
    return this.startOfDay(new Date());
  }

  private startOfDay(date: Date): Date {
    const normalized = new Date(date);
    normalized.setHours(0, 0, 0, 0);
    return normalized;
  }

  private isPastDate(date: Date): boolean {
    return this.startOfDay(date).getTime() < this.startOfToday().getTime();
  }

  private buildDefaultFormModel(defaultDate?: Date): EventFormModel {
    const baseDate = this.startOfDay(defaultDate ?? new Date());
    const hebrewParts = toHebrewParts(baseDate);
    return {
      name: '',
      eventCategory: '',
      guestCount: 50,
      menuType: '',
      status: 'טיוטה',
      notes: '',
      eventDate: baseDate,
      eventTime: '',
      hebrewParts,
      hebrewLabel: renderHebrewLabelFromParts(hebrewParts),
      
      // מיקום
      address: '',
      city: '',
      
      // כלים - ברירת מחדל חד"פ
      isRealDishes: false,
      
      // בעלי אירוע דינמיים - מתחילים עם אחד ריק
      owners: [{ name: '', phone: '', email: '' }],
      venueName: '',
      floor: undefined,
      hasElevator: false,
      accessCode: '',
      onsiteContactName: '',
      onsiteContactPhone: '',
      hallOwnerName: '',
      hallOwnerPhone: '',
      seatingSides: [],
      hasNearbyParking: false,
      hasBackEntrance: false,
      requiresCarts: false,
      accessNotes: '',
      dishwareType: 'חד פעמי',
      deliveryContentsNotes: '',
      lastMinuteItems: '',
      equipmentDropoffLocation: '',
      checkRefrigerator: false,
      checkFreezer: false,
      checkHotPlate: false,
      connectGas: false,
      putInRefrigerator: false,
      putInFreezer: false,
      putOnHotPlate: false,
      countBoxes: false,
      checkDrinks: false,
      checkRolls: false,
      deliverySpecialNotes: '',
      selectedDeliveryNoteTemplateIds: [],
      driverTexts: {},
      boxes: [{ boxType: '', quantity: 1, notes: '' }]
    };
  }
  
  // הוספת בעל אירוע חדש
  addOwner(): void {
    this.eventForm.owners.push({ name: '', phone: '', email: '' });
  }
  
  // הסרת בעל אירוע
  removeOwner(index: number): void {
    if (this.eventForm.owners.length > 1) {
      this.eventForm.owners.splice(index, 1);
    } else {
      // אם זה האחרון, פשוט לנקות אותו
      this.eventForm.owners[0] = { name: '', phone: '', email: '' };
    }
  }

  private buildHebrewYearOptions(centerYear: number): { label: string; value: number }[] {
    return getHebrewYearsRange(centerYear, 2, 6).map((year: number) => ({
      label: hebrewYearToGematriya(year),
      value: year
    }));
  }

  private buildHebrewDayOptions(month: number, year: number): { label: string; value: number }[] {
    const maxDay = getHebrewMonthLength(month, year);
    const options: { label: string; value: number }[] = [];
    for (let day = 1; day <= maxDay; day++) {
      options.push({
        label: hebrewDayToLetters(day, month, year),
        value: day
      });
    }
    return options;
  }

  private refreshHebrewSelectors(centerYear: number): void {
    this.hebrewMonthOptions = buildHebrewMonthOptions(centerYear);
    this.hebrewYearOptions = this.buildHebrewYearOptions(centerYear);
    // עדכון אפשרויות היום לפי החודש והשנה הנוכחיים
    const month = this.eventForm?.hebrewParts.month || 1;
    const year = this.eventForm?.hebrewParts.year || centerYear;
    this.hebrewDayOptions = this.buildHebrewDayOptions(month, year);
  }

  private buildGregorianRange(reference: Date): CalendarRange {
    const start = new Date(reference.getFullYear(), reference.getMonth(), 1);
    const end = new Date(reference.getFullYear(), reference.getMonth() + 1, 0);
    return { start, end };
  }

  private buildHebrewRange(parts: HebrewDateParts): CalendarRange {
    const normalized = sanitizeHebrewParts({ ...parts, day: 1 }, parts.year);
    const days = getHebrewMonthLength(normalized.month, normalized.year);
    const start = hebrewPartsToGregorian({ ...normalized });
    const end = hebrewPartsToGregorian({ day: days, month: normalized.month, year: normalized.year });
    return { start: this.startOfDay(start), end: this.endOfDay(end) };
  }

  private endOfDay(date: Date): Date {
    const normalized = new Date(date);
    normalized.setHours(23, 59, 59, 999);
    return normalized;
  }

  private isWithinRange(value: Date | string, range: CalendarRange): boolean {
    const date = this.startOfDay(this.toDate(value));
    return date >= this.startOfDay(range.start) && date <= this.endOfDay(range.end);
  }

  get calendarTitle(): string {
    return this.viewMode === 'gregorian'
      ? new Intl.DateTimeFormat('he-IL', { month: 'long', year: 'numeric' }).format(this.currentMonth)
      : formatHebrewMonthTitle(this.currentHebrewMonth.month, this.currentHebrewMonth.year);
  }

  isFormValid(): boolean {
    return this.missingRequiredFields().length === 0;
  }

  isStatusFieldDisabled(): boolean {
    if (this.eventFormMode === 'create') {
      return true;
    }
    const matchingEvent = this.events.find(event => event.id === this.eventForm.id);
    if (!matchingEvent) {
      return true;
    }
    // For now, all statuses can be modified - can add logic later
    return false;
  }

  // ── another meal of the same event (user 2026-12-09: e.g. ליל שבת + שבת יום) ──
  mealDialogVisible = false;
  mealSaving = false;
  mealForm: { category: string | null; menuType: string | null; guestCount: number | null; date: string; time: string } =
    { category: null, menuType: null, guestCount: null, date: '', time: '' };

  openMealDialog(event: Event): void {
    const day = event.date ? new Date(event.date) : new Date();
    this.mealForm = {
      category: null,
      menuType: null,
      guestCount: event.guestCount || null,
      date: `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`,
      time: '',
    };
    this.mealDialogVisible = true;
  }

  saveMeal(event: Event): void {
    if (!this.mealForm.menuType) return;
    this.mealSaving = true;
    const time = this.mealForm.time || '12:00';
    this.eventService.createMeal(event.id, {
      menu_type: this.mealForm.menuType,
      guest_count: this.mealForm.guestCount || undefined,
      date: this.mealForm.date ? `${this.mealForm.date}T${time}:00` : undefined,
      event_time: this.mealForm.time || undefined,
    }).pipe(take(1), takeUntil(this.destroy$)).subscribe({
      next: created => {
        this.mealSaving = false;
        this.mealDialogVisible = false;
        this.messageService.add({ severity: 'success', summary: 'הסעודה נוספה', detail: created.name, life: 3000 });
        this.loadEvents();
        this.openEventDetails(mapApiEventToEvent(created));
      },
      error: error => {
        this.mealSaving = false;
        this.messageService.add({ severity: 'error', summary: 'לא ניתן להוסיף סעודה', detail: apiErrorMessage(error, 'אירעה שגיאה. אפשר לנסות שוב.'), life: 7000 });
      },
    });
  }

  openMeal(mealId: number): void {
    this.openEventById(mealId);
  }

  get menuTemplateSelectItems(): { label: string; value: string; template: MenuTemplate }[] {
    return this.menuItemsOf(this.eventMenuCategory);
  }

  // ── category first, then a menu of that category (user 2026-12-30) ──
  eventMenuCategory: string | null = null;

  menuItemsOf(category: string | null): { label: string; value: string; template: MenuTemplate }[] {
    return this.menuTemplates.filter(t => !category || t.category_key === category).map(t => ({ label: t.name, value: t.name, template: t }));
  }

  get menuCategoryOptions(): { label: string; value: string }[] {
    return [...new Map(this.menuTemplates.map(t => [t.category_key || '', t.category_name || ''])).entries()]
      .map(([value, label]) => ({ value, label }));
  }

  menuCategoryOf(menuType: string | null | undefined): MenuTemplate | undefined {
    return this.menuTemplates.find(t => t.name === menuType);
  }

  /** A menu of another category is not kept; a category with one menu chooses it. */
  onMenuCategoryChange(category: string | null): void {
    this.eventMenuCategory = category;
    const menus = this.menuItemsOf(category);
    if (menus.some(menu => menu.value === this.eventForm.menuType)) return;
    this.eventForm.menuType = menus.length === 1 ? menus[0].value : '';
    this.onMenuChange();
  }

  onMealCategoryChange(category: string | null): void {
    this.mealForm.category = category;
    const menus = this.menuItemsOf(category);
    if (!menus.some(menu => menu.value === this.mealForm.menuType)) this.mealForm.menuType = menus.length === 1 ? menus[0].value : null;
  }

  loadMenuTemplates(): void {
    this.loadingMenuTemplates = true;
    this.menuService.getMenuTemplates()
      .pipe(take(1))
      .subscribe({
        next: (templates: MenuTemplate[]) => {
          this.menuTemplates = templates;
          this.eventMenuCategory ??= this.menuCategoryOf(this.eventForm?.menuType)?.category_key ?? null;
          this.loadingMenuTemplates = false;
        },
        error: () => {
          this.loadingMenuTemplates = false;
        }
      });
  }

  loadEventCategories(): void {
    this.loadingEventCategories = true;
    this.lookupService.getAllLookupData()
      .pipe(take(1))
      .subscribe({
        next: data => {
          this.eventCategories = data.event_categories || [];
          this.loadingEventCategories = false;
        },
        error: () => {
          this.eventCategories = [];
          this.loadingEventCategories = false;
        }
      });
  }

  /** Driver sheet text defaults (Settings); the form shows the event's own copy when there is one. */
  driverTextSections: DriverTextSection[] = [];

  loadDriverTexts(): void {
    this.eventService.getDriverTexts().pipe(take(1)).subscribe({
      next: sections => { this.driverTextSections = sections; },
      error: () => { this.driverTextSections = []; }
    });
  }

  driverSection(key: string): DriverTextSection | undefined {
    return this.driverTextSections.find(section => section.key === key);
  }

  driverTextHtml(key: string): string {
    return this.eventForm?.driverTexts?.[key] ?? this.driverSection(key)?.html ?? '';
  }

  isDriverTextCustom(key: string): boolean {
    return !!this.eventForm?.driverTexts?.[key];
  }

  onDriverTextChange(key: string, html: string): void {
    if (!this.eventForm.driverTexts) this.eventForm.driverTexts = {};
    // Same as the default -> keep following the default.
    this.eventForm.driverTexts[key] = html === this.driverSection(key)?.html ? null : html;
  }

  resetEventDriverText(key: string): void {
    this.eventForm.driverTexts = { ...(this.eventForm.driverTexts || {}), [key]: null };
  }

  ownersSummary(): string {
    return (this.eventForm?.owners || [])
      .filter(o => o.name?.trim() || o.phone?.trim())
      .map(o => [o.name?.trim() || 'ללא שם', o.phone?.trim()].filter(Boolean).join(' '))
      .join(' | ');
  }

  loadDeliveryNoteTemplates(): void {
    this.eventService.getDeliveryNoteTemplates()
      .pipe(take(1))
      .subscribe({
        next: (templates: DeliveryNoteTemplate[]) => {
          this.deliveryNoteTemplates = templates;
        },
        error: () => {
          this.deliveryNoteTemplates = [];
        }
      });
  }

  hasOwners(event: Event | null): boolean {
    if (!event) return false;
    return !!(event.owners && event.owners.length > 0);
  }

  trackByIndex(index: number): number {
    return index;
  }

  addBoxRow(): void {
    this.eventForm.boxes.push({ boxType: '', quantity: 1, notes: '' });
  }

  removeBoxRow(index: number): void {
    if (this.eventForm.boxes.length > 1) {
      this.eventForm.boxes.splice(index, 1);
    } else {
      this.eventForm.boxes[0] = { boxType: '', quantity: 1, notes: '' };
    }
  }

  toggleDeliveryNote(templateId: number, checked: boolean): void {
    const ids = new Set(this.eventForm.selectedDeliveryNoteTemplateIds || []);
    if (checked) {
      ids.add(templateId);
    } else {
      ids.delete(templateId);
    }
    this.eventForm.selectedDeliveryNoteTemplateIds = Array.from(ids);
  }

  /** The list of Settings, and a note this event ticked before it was removed or reworded there. */
  get deliveryNoteOptions(): { id: number; note: string }[] {
    const listed = this.deliveryNoteTemplates;
    const earlier = (this.eventForm.earlierDeliveryNotes || []).filter(n => !listed.some(t => t.id === n.templateId));
    return earlier.length ? [...listed, ...earlier.map(n => ({ id: n.templateId, note: n.note }))] : listed;
  }

  trackById(_: number, row: { id: number }): number { return row.id; }

  isDeliveryNoteSelected(templateId: number): boolean {
    return (this.eventForm.selectedDeliveryNoteTemplateIds || []).includes(templateId);
  }

  getChecklistValue(key: string): boolean {
    return !!(this.eventForm as any)[key];
  }

  setChecklistValue(key: string, checked: boolean): void {
    (this.eventForm as any)[key] = checked;
  }

  private buildDeliveryPayload(): Partial<EventCreate> {
    const boxes = (this.eventForm.boxes || [])
      .filter(box => box.boxType && box.boxType.trim())
      .map(box => ({
        box_type: box.boxType.trim(),
        quantity: box.quantity || 1,
        notes: box.notes?.trim() || null
      }));

    return {
      is_real_dishes: this.eventForm.dishwareType === this.dishwareTypeOptions[0].value,
      venue_name: this.eventForm.venueName?.trim() || null,
      floor: this.eventForm.floor,
      has_elevator: this.eventForm.hasElevator,
      access_code: this.eventForm.accessCode?.trim() || null,
      onsite_contact_name: this.eventForm.onsiteContactName?.trim() || null,
      onsite_contact_phone: this.eventForm.onsiteContactPhone?.trim() || null,
      hall_owner_name: this.eventForm.hallOwnerName?.trim() || null,
      hall_owner_phone: this.eventForm.hallOwnerPhone?.trim() || null,
      seating_sides: this.eventForm.seatingSides
        .filter(side => side.side?.trim() || side.places)
        .map(side => ({ side: side.side?.trim() || '', places: side.places ?? null, arrangement: side.arrangement?.trim() || '' })),
      has_nearby_parking: this.eventForm.hasNearbyParking,
      has_back_entrance: this.eventForm.hasBackEntrance,
      requires_carts: this.eventForm.requiresCarts,
      access_notes: this.eventForm.accessNotes?.trim() || null,
      dishware_type: this.eventForm.dishwareType,
      delivery_contents_notes: this.eventForm.deliveryContentsNotes?.trim() || null,
      last_minute_items: this.eventForm.lastMinuteItems?.trim() || null,
      equipment_dropoff_location: this.eventForm.equipmentDropoffLocation?.trim() || null,
      check_refrigerator: this.eventForm.checkRefrigerator,
      check_freezer: this.eventForm.checkFreezer,
      check_hot_plate: this.eventForm.checkHotPlate,
      connect_gas: this.eventForm.connectGas,
      put_in_refrigerator: this.eventForm.putInRefrigerator,
      put_in_freezer: this.eventForm.putInFreezer,
      put_on_hot_plate: this.eventForm.putOnHotPlate,
      count_boxes: this.eventForm.countBoxes,
      check_drinks: this.eventForm.checkDrinks,
      check_rolls: this.eventForm.checkRolls,
      delivery_special_notes: this.eventForm.deliverySpecialNotes?.trim() || null,
      selected_delivery_note_template_ids: this.eventForm.selectedDeliveryNoteTemplateIds || [],
      driver_texts: this.eventForm.driverTexts || {},
      boxes
    };
  }

  /**
   * תיקון באג: המרת תאריך לפורמט ISO datetime עם שעת צהריים
   * שימוש ב-12:00 UTC מונע הסטת יום בכל timezone בעולם
   * (toISOString על חצות מקומי גורם להסטה אחורה באזורים מזרחיים)
   */
  private formatDateForAPI(date: Date): string {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}T12:00:00.000Z`;
  }

  /** The server's Hebrew text when there is one, otherwise a general message. */
  private extractErrorMessage(error: any): string {
    return apiErrorMessage(error, error?.status === 404
      ? 'האירוע לא נמצא. ייתכן שהוא נמחק'
      : 'אירעה שגיאה בעת השמירה. אנא בדקו את הנתונים ונסו שוב.');
  }
}
