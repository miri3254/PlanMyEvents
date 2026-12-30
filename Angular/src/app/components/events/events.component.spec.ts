import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { RouterTestingModule } from '@angular/router/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { ActivatedRoute } from '@angular/router';
import { NEVER, of } from 'rxjs';

import { EventsComponent } from './events.component';
import { ApiEventService } from '../../services/api-event.service';
import { ApiLookupService } from '../../services/api-lookup.service';
import { ApiMenuService } from '../../services/api-menu.service';
import { ApiProductService } from '../../services/api-product.service';
import { ApiToolService } from '../../services/api-tool.service';
import { MessageService, ConfirmationService } from 'primeng/api';
import { Event, EventStatus } from '../../core/models';

const makeEvent = (overrides: Partial<Event> = {}): Event => ({
  id: 1,
  name: 'אירוע בדיקה',
  guestCount: 100,
  menuType: 'תפריט בשרי',
  date: '2025-12-31',
  status: 'מאושר' as EventStatus,
  owners: [],
  dishes: [],
  ...overrides
});

describe('EventsComponent', () => {
  let component: EventsComponent;
  let fixture: ComponentFixture<EventsComponent>;
  let mockEventService: jasmine.SpyObj<ApiEventService>;
  let mockLookupService: jasmine.SpyObj<ApiLookupService>;
  let mockMenuService: jasmine.SpyObj<ApiMenuService>;
  let mockProductService: jasmine.SpyObj<ApiProductService>;
  let mockToolService: jasmine.SpyObj<ApiToolService>;

  beforeEach(async () => {
    mockEventService = jasmine.createSpyObj('ApiEventService', [
      'getEvents',
      'getEvent',
      'updateStock',
      'createEvent',
      'updateEvent',
      'deleteEvent',
      'updateEventStatus',
      'getDeliveryNoteTemplates',
      'getDriverTexts',
      'previewEventPrice',
      'getCalculationSummary'
    ]);
    mockLookupService = jasmine.createSpyObj('ApiLookupService', ['getLookupCategory', 'getAllLookupData']);
    mockMenuService = jasmine.createSpyObj('ApiMenuService', ['getMenuTemplates']);
    mockProductService = jasmine.createSpyObj('ApiProductService', ['getProducts']);
    mockToolService = jasmine.createSpyObj('ApiToolService', ['getTools', 'getAllTools']);

    mockEventService.getEvents.and.returnValue(of({ items: [], total: 0 } as any));
    mockEventService.getDeliveryNoteTemplates.and.returnValue(of([]));
    (mockEventService as any).documentOptions = { plain: false, allMeals: false, procedures: true };
    mockEventService.getDriverTexts.and.returnValue(of([
      { key: 'driver_stage_1', title: 'שלב 1', html: '<ol><li>ברירת מחדל</li></ol>', is_custom: false }
    ]));
    mockEventService.previewEventPrice.and.returnValue(of(null as any));
    mockLookupService.getLookupCategory.and.returnValue(of([]));
    mockLookupService.getAllLookupData.and.returnValue(of({ event_categories: [] } as any));
    mockMenuService.getMenuTemplates.and.returnValue(of([]));
    mockProductService.getProducts.and.returnValue(of({ items: [], total: 0 } as any));
    mockToolService.getTools.and.returnValue(of({ items: [], total: 0 } as any));
    mockToolService.getAllTools.and.returnValue(of([]));

    await TestBed.configureTestingModule({
      imports: [
        EventsComponent,
        RouterTestingModule,
        NoopAnimationsModule
      ],
      providers: [
        provideHttpClient(), provideHttpClientTesting(),
        {
          provide: ActivatedRoute,
          useValue: {
            queryParams: of({}),
            params: of({})
          }
        },
        { provide: ApiEventService, useValue: mockEventService },
        { provide: ApiLookupService, useValue: mockLookupService },
        { provide: ApiMenuService, useValue: mockMenuService },
        { provide: ApiProductService, useValue: mockProductService },
        { provide: ApiToolService, useValue: mockToolService },
        MessageService,
        ConfirmationService
      ]
    }).compileComponents();

    fixture = TestBed.createComponent(EventsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('loads and displays tablecloths automatically when event details open', () => {
    mockEventService.getCalculationSummary.and.returnValue(of({
      event_id: 1, product_requirements: [{ source_type: 'rolls', quantity: 105, formula_label: 'מנות * 1.5' }], charge_requirements: [], warnings: [],
      tool_requirements: [{ source_type: 'tablecloths', quantity: 11, formula_label: '9 + 2' }]
    } as any));
    component.openEventDetails(makeEvent({ status: 'טיוטה' as EventStatus, guestCount: 70 }));
    fixture.detectChanges();
    expect(mockEventService.getCalculationSummary).toHaveBeenCalledWith(1);
    expect(component.activeDetailTab).toBe('overview');
    expect(fixture.nativeElement.textContent).toContain('מפות כולל ספייר');
    const stats = Array.from(fixture.nativeElement.querySelectorAll('.ov-stat') as NodeListOf<HTMLElement>)
      .map(el => Array.from(el.querySelectorAll('span')).map(span => span.textContent!.trim()).join(' '));
    expect(stats).toContain('11 מפות כולל ספייר');
    expect(stats).toContain('105 לחמניות');
  });

  it('lets a tray event set its own number of tablecloths', () => {
    mockEventService.getCalculationSummary.and.returnValue(of({
      event_id: 1, product_requirements: [], charge_requirements: [], warnings: [], settings: { table_shape: 'rectangle', tray_tablecloths: null },
      tool_requirements: [{ source_type: 'tablecloths', quantity: 2, details: { tray: true, base_quantity: 2, spare_quantity: 0 } }]
    } as any));
    component.openEventDetails(makeEvent({ status: 'טיוטה' as EventStatus, guestCount: 200 }));
    fixture.detectChanges();
    expect(component.isTrayTablecloths()).toBeTrue();
    expect(fixture.nativeElement.textContent).toContain('ברירת מחדל');
    expect(fixture.nativeElement.textContent).not.toContain('מפות כולל ספייר');
    component.onTrayTableclothsChange(0);
    expect(component.calculationSummary!.settings!.tray_tablecloths).toBe(0);
  });

  it('keeps the count inputs between checks (a rebuild on every check froze the page)', () => {
    mockEventService.getCalculationSummary.and.returnValue(of({ event_id: 1, waiter_count: 4, table_count: 13,
      product_requirements: [], charge_requirements: [], tool_requirements: [], warnings: [], settings: {} } as any));
    component.openEventDetails(makeEvent({ status: 'טיוטה' as EventStatus, guestCount: 100 }));
    component.activeDetailTab = 'calculations';
    fixture.detectChanges();
    const input = document.querySelector('.typed-counts input');
    fixture.detectChanges();
    expect(input).toBeTruthy();
    expect(document.querySelector('.typed-counts input')).toBe(input);
  });

  it('should load events on init', () => {
    expect(mockEventService.getEvents).toHaveBeenCalled();
  });

  it('should start with "all" filter selected', () => {
    expect(component.selectedFilter).toBe('all');
  });

  it('should change selected filter when setFilter is called', () => {
    component.setFilter('past');
    expect(component.selectedFilter).toBe('past');
  });

  it('should filter for cancelled events', () => {
    component.events = [
      makeEvent({ id: 1, name: 'אירוע פעיל', status: 'מאושר' }),
      makeEvent({ id: 2, name: 'אירוע מבוטל', status: 'בוטל' })
    ];
    component.setFilter('cancelled');
    expect(component.filteredEvents.every(e => e.status === 'בוטל')).toBeTrue();
  });

  it('should show all events when filter is "all"', () => {
    component.events = [
      makeEvent({ id: 1, status: 'טיוטה' }),
      makeEvent({ id: 2, status: 'מאושר' }),
      makeEvent({ id: 3, status: 'בוטל' })
    ];
    component.setFilter('all');
    expect(component.filteredEvents.length).toBe(3);
  });

  it('lists the nearest event first and past events last', () => {
    const at = (days: number) => { const d = new Date(); d.setDate(d.getDate() + days); return d.toISOString(); };
    (component as any).events = [[1, 30], [2, -2], [3, 0], [4, 5], [5, -40]].map(([id, days]) => ({ id, name: `${id}`, date: at(days), status: 'טיוטה' }));
    component.setFilter('all');
    expect(component.filteredEvents.map(e => e.id)).toEqual([3, 4, 1, 2, 5]);
  });

  it('sends an erased hour and address as empty', () => {
    component.openCreateForm(new Date(2026, 11, 20));
    component.eventForm.venueName = '  ';
    expect((component as any).buildDeliveryPayload().venue_name).toBeNull();
  });

  it('should start in list-first page layout', () => {
    expect(component.pageLayout).toBe('list-first');
  });

  it('should navigate to next month when changeMonth(1) is called', () => {
    const originalMonth = new Date(component.currentMonth);
    component.changeMonth(1);
    expect(component.currentMonth.getMonth()).toBe((originalMonth.getMonth() + 1) % 12);
  });

  it('should navigate to previous month when changeMonth(-1) is called', () => {
    const month = component.currentMonth;
    const originalMonth = month.getMonth();
    component.changeMonth(-1);
    const expected = originalMonth === 0 ? 11 : originalMonth - 1;
    expect(component.currentMonth.getMonth()).toBe(expected);
  });

  it('should reset to today when goToToday is called', () => {
    component.changeMonth(3);
    component.goToToday();
    const now = new Date();
    expect(component.currentMonth.getMonth()).toBe(now.getMonth());
    expect(component.currentMonth.getFullYear()).toBe(now.getFullYear());
  });

  it('should load menu templates on init', () => {
    expect(mockMenuService.getMenuTemplates).toHaveBeenCalled();
  });
  it('shows an old {rectangle, square, extra} tablecloth split as rows of other table types', () => {
    const settings: any = { table_shape: 'rectangle', tablecloth_split: { rectangle: 7, square: 6, extra: [{ name: 'מזרח', quantity: 2 }] } };
    (component as any).normalizeTableclothSplit(settings);
    expect(settings.tablecloth_split).toEqual({ rows: [
      { shape: 'square', quantity: 6, mode: 'replace' },
      { shape: 'rectangle', quantity: 2, mode: 'add', name: 'מזרח' },
    ] });
  });

  describe('event form (2026-11-30)', () => {
    beforeEach(() => component.openCreateForm(new Date(2026, 11, 20)));

    it('new events can only be drafts and start without a silent menu/category', () => {
      expect(component.eventFormStatusOptions.map(o => o.value)).toEqual(['טיוטה' as any]);
      expect(component.isStatusFieldDisabled()).toBeTrue();
      expect(component.eventForm.menuType).toBe('');
      expect(component.missingRequiredFields()).toEqual(['שם משפחה', 'סוג השמחה', 'תפריט']);
    });

    it('save with missing fields explains, marks the fields and returns to the first tab', () => {
      component.eventFormTab = 'delivery';
      component.submitEventForm();
      expect(component.eventFormTab).toBe('basic');
      expect(component.fieldInvalid('menu')).toBeTrue();
      expect(mockEventService.createEvent).not.toHaveBeenCalled();
    });

    it('keeps an owner that has only a phone', () => {
      component.eventForm.owners = [{ name: '', phone: '050-1234567', email: '' }, { name: '', phone: '', email: '' }];
      expect((component as any).buildOwnersPayload()).toEqual([{ name: '', phone: '050-1234567', email: null, order: 0 }]);
    });

    it('prefills seating halves for non-tray menus, follows guests until edited, clears for tray menus', () => {
      (component as any).menuTemplates = [{ name: 'רגיל', is_tray_menu: false }, { name: 'מגשים', is_tray_menu: true }];
      component.eventForm.menuType = 'רגיל';
      component.eventForm.guestCount = 101;
      component.onGuestCountChange();
      expect(component.eventForm.seatingSides.map(s => [s.side, s.places, s.arrangement]))
        .toEqual([['נשים', 51, ''], ['גברים', 50, ''], ['מזרח', null, 'מלבן']] as any);
      component.eventForm.seatingSides[0].places = 40; // user edit -> no more auto updates
      component.eventForm.guestCount = 200;
      component.onGuestCountChange();
      expect(component.eventForm.seatingSides[0].places).toBe(40);
      component.eventForm.seatingSides = [];
      component.onMenuChange();
      component.eventForm.menuType = 'מגשים';
      component.onMenuChange();
      expect(component.eventForm.seatingSides).toEqual([]);
    });

    it('driver text: editing keeps an event copy, same-as-default or reset follows the default', () => {
      expect(component.driverTextHtml('driver_stage_1')).toBe('<ol><li>ברירת מחדל</li></ol>');
      component.onDriverTextChange('driver_stage_1', '<ol><li><mark>רק לאירוע</mark></li></ol>');
      expect(component.isDriverTextCustom('driver_stage_1')).toBeTrue();
      expect((component as any).buildDeliveryPayload().driver_texts).toEqual({ driver_stage_1: '<ol><li><mark>רק לאירוע</mark></li></ol>' });
      component.resetEventDriverText('driver_stage_1');
      expect(component.isDriverTextCustom('driver_stage_1')).toBeFalse();
      component.onDriverTextChange('driver_stage_1', '<ol><li>ברירת מחדל</li></ol>');
      expect((component as any).buildDeliveryPayload().driver_texts).toEqual({ driver_stage_1: null });
    });

    it('warns when seating places differ from guests; dishware is disposable or real only', () => {
      component.eventForm.guestCount = 100;
      component.eventForm.seatingSides = [{ side: 'גברים', places: 60, arrangement: '' }];
      expect(component.seatingHints.some(h => h.type === 'warn')).toBeTrue();
      expect(component.dishwareTypeOptions.map(o => o.value)).toEqual(['כלים אמיתיים', 'חד פעמי']);
      component.onDishwareTypeChange('חד פעמי');
      expect(component.eventForm.isRealDishes).toBeFalse();
    });
  });

  it('fits typed seating places to the guest count, keeping proportions and the exact sum', () => {
    component.eventForm = { guestCount: 100, seatingSides: [
      { side: 'נשים', places: 40, arrangement: '' },
      { side: 'גברים', places: 20, arrangement: '' },
      { side: 'מזרח', places: null, arrangement: 'מלבן' },
    ] } as any;
    expect(component.seatingMismatch).toBeTrue();
    component.fitSeatingToGuests();
    expect(component.eventForm.seatingSides.map(side => side.places)).toEqual([67, 33, null]);
    expect(component.seatingMismatch).toBeFalse();
  });

  it('chooses a category first, and then only its menus (2026-12-30)', () => {
    const menu = (name: string, category_key: string, category_name: string) => ({ name, category_key, category_name });
    component.menuTemplates = [menu('ליל שבת', 'shabbat', 'שבת'), menu('שבת יום', 'shabbat', 'שבת'), menu('מתוק', 'sweet', 'שולחן מתוק')] as any;
    component.openCreateForm();
    component.onMenuCategoryChange('shabbat');
    expect(component.menuCategoryOptions.map(option => option.label)).toEqual(['שבת', 'שולחן מתוק']);
    expect(component.menuTemplateSelectItems.map(item => item.value)).toEqual(['ליל שבת', 'שבת יום']);
    component.eventForm.menuType = 'שבת יום';
    component.onMenuCategoryChange('sweet');
    expect(component.eventForm.menuType).toBe('מתוק'); // the only one
    component.onMenuCategoryChange('shabbat');
    expect(component.eventForm.menuType).toBe('');
  });

  it('kinds of rolls may add up to more than 100% of the amount of the menu', () => {
    const roll_splits = [50, 50, 20].map(percent => ({ name: 'סוג', source: 'manual', price_per_unit: 1, percent, quantity: 0 }));
    (component as any).prepareCalculationSummary({ settings: { roll_splits }, tool_requirements: [],
      product_requirements: [150, 150, 60].map(quantity => ({ source_type: 'rolls', quantity, details: { total: 300 } })) });
    expect([component.getRollTotal(), component.getRollSplitQuantityTotal(), component.getRollPercentTotal()]).toEqual([300, 360, 120]);
    expect(component.hasInvalidRollSplits()).toBeFalse();
    component.removeRollSplit(0);
    expect(component.hasInvalidRollSplits()).toBeTrue();
  });

  describe('documents', () => {
    it('opens the chosen document in the chosen format, and warns only on a delivery sheet with missing details', () => {
      const openDocument = jasmine.createSpy('openDocument');
      (mockEventService as any).openDocument = openDocument;
      const event = { id: 7, dishes: [], owners: [] } as any;
      component.openDocument(event, 'waiter', 'docx');
      expect(openDocument).toHaveBeenCalledOnceWith(7, 'waiter', 'docx');
      const confirm = spyOn((component as any).confirmationService, 'confirm');
      component.openDocument(event, 'delivery', 'pdf');
      expect(confirm).toHaveBeenCalled();
      expect(openDocument).toHaveBeenCalledTimes(1);
    });
  });

  describe('saving next to another window (2026-12-27)', () => {
    const api = (over: object = {}) => ({
      id: 7, name: 'חתונה כהן', event_category: 'חתונה', menu_type: 'בשרי', date: '2027-01-10T12:00:00', event_time: '18:00',
      guest_count: 100, status: 'טיוטה', notes: 'ישן', address: 'רחוב 1', city: 'עיר', owners: [{ id: 1, name: 'כהן', phone: '1' }],
      seating_sides: [{ side: 'א', places: 100, arrangement: '' }], dishes: [], updated_at: '2026-12-27T10:00:00', ...over,
    }) as any;
    let confirm: jasmine.Spy;

    const open = () => {
      mockEventService.getEvents.and.returnValue(of({ items: [api()], total: 1 } as any));
      component.loadEvents();
      component.openEditForm(component.events[0]);
      confirm = spyOn((component as any).confirmationService, 'confirm');
      mockEventService.getCalculationSummary.and.returnValue(NEVER);
      mockEventService.updateEvent.and.callFake((_id, data) => of(api(data)));
    };

    it('sends only the changed fields, with the version it was checked against', () => {
      open();
      component.eventForm.notes = 'חדש';
      mockEventService.getEvent.and.returnValue(of(api({ city: 'אחרת', status: 'מאושר', owners: [{ id: 9, name: 'כהן', phone: '1' }], updated_at: '2026-12-27T11:00:00' })));
      component.submitEventForm();
      expect(confirm).not.toHaveBeenCalled();
      expect(mockEventService.updateEvent).toHaveBeenCalledOnceWith(7, { notes: 'חדש', expected_updated_at: '2026-12-27T11:00:00' });
      expect(mockEventService.updateEventStatus).not.toHaveBeenCalled(); // the other window's approval stays
    });

    it('asks when both windows changed the same field, and keeps the form when refused', () => {
      open();
      component.eventForm.notes = 'שלי';
      mockEventService.getEvent.and.returnValue(of(api({ notes: 'של החלון השני' })));
      component.submitEventForm();
      const question = confirm.calls.mostRecent().args[0];
      expect(question.message).toContain('הערות');
      expect(mockEventService.updateEvent).not.toHaveBeenCalled();
      question.reject();
      expect(component.eventForm.notes).toBe('שלי');
      expect(component.eventFormSubmitting).toBeFalse();
      question.accept();
      expect(mockEventService.updateEvent).toHaveBeenCalled();
    });

    it('asks before leaving the page only when there are unsaved changes', () => {
      open();
      const answers: boolean[] = [];
      component.confirmLeave().subscribe(leave => answers.push(leave));
      expect(answers).toEqual([true]);

      component.eventForm.notes = 'חדש';
      const refresh = new window.Event('beforeunload', { cancelable: true });
      component.onBeforeUnload(refresh as BeforeUnloadEvent); // karma stops on a real one
      expect(refresh.defaultPrevented).toBeTrue();
      component.confirmLeave().subscribe(leave => answers.push(leave));
      expect(answers.length).toBe(1);
      confirm.calls.mostRecent().args[0].reject();
      expect(answers).toEqual([true, false]);
      expect(component.eventFormVisible).toBeTrue();
    });
  });

  it('describes what the stock of a changed event still has to take or give back', () => {
    expect(component.stockDifferenceText({ name: 'עוף', amount: 20, unit: 'יחידות' })).toBe('עוף: יירדו עוד 20 יחידות');
    expect(component.stockDifferenceText({ name: 'עוף', amount: -5, unit: 'יחידות' })).toBe('עוף: יחזרו למלאי 5 יחידות');
    expect(component.isStockOutdated({ stockDifference: [] } as any)).toBeFalse();
  });
});
