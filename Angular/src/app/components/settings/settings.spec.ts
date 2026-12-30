import { TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ActivatedRoute, Router, provideRouter } from '@angular/router';
import { ConfirmationService, MessageService } from 'primeng/api';
import { of } from 'rxjs';
import { SettingsComponent } from './settings';

describe('SettingsComponent saving (2026-12-27)', () => {
  let component: SettingsComponent;
  let http: HttpTestingController;
  const tick = () => new Promise(resolve => setTimeout(resolve));

  beforeEach(() => {
    TestBed.overrideComponent(SettingsComponent, { set: { template: '' } });
    TestBed.configureTestingModule({
      imports: [SettingsComponent, NoopAnimationsModule],
      providers: [MessageService, provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    component = TestBed.createComponent(SettingsComponent).componentInstance;
    http = TestBed.inject(HttpTestingController);
    http.match(() => true); // what the page loads at start
  });

  it('shows the stock timing button only for a real change', () => {
    expect(component.stockTimingChanged).toBeFalse();
    component.stockTiming.mode = 'before';
    expect(component.stockTimingChanged).toBeTrue();
    component.cancelStockTiming();
    expect(component.stockTimingChanged).toBeFalse();
    component.stockTiming.hours = 5; // hours mean nothing for "the day after"
    expect(component.stockTimingChanged).toBeFalse();
  });

  it('finds a setting by what is inside the subject', () => {
    component.search = 'עמלת אשראי';
    component.filterSections();
    expect(component.visibleGroups.flatMap(group => group.sections.map(item => item.section.key))).toEqual(['prices']);
    expect(component.visibleGroups[0].sections[0].found).toEqual(['עמלת אשראי']);
    component.search = '';
    component.filterSections();
    expect(component.visibleGroups.length).toBe(component.groups.length);
  });

  it('shows each unit conversion once, and an emptied number goes back', () => {
    const row = (id: number, fromUnit: string, toUnit: string, factor: number, isSystem = false) => ({ id, fromUnit, toUnit, factor, isSystem });
    component.loadUnitConversions();
    http.expectOne(r => r.url.endsWith('/unit-conversions')).flush({ total: 6, items: [
      row(1, 'גרם', 'ק"ג', 0.001, true), row(2, 'ק"ג', 'גרם', 1000, true), row(3, 'גרם', 'כף', 0.05), row(4, 'כף', 'גרם', 20),
      row(5, 'שרוול', 'חבילה', 10), row(6, 'חבילה', 'שרוול', 0.1)] });
    const [own, fixed] = component.conversionParts;
    expect(own.rows.map(r => r.id)).toEqual([4, 5]);
    expect(fixed.rows.map(r => r.id)).toEqual([2]);
    own.rows[0].factor = null as unknown as number;
    component.updateConversion(own.rows[0]);
    expect(own.rows[0].factor).toBe(20);
    expect(http.match(r => r.method === 'PUT').length).toBe(0);
  });

  it('keeps the calculations alive between their subjects and hides them elsewhere', () => {
    component.selectSection('rounding');
    expect(component.calculationTab).toBe('rounding');
    component.selectSection('units');
    expect(component.calculationTab).toBeNull();
    expect(component.calculationsOpened).toBeTrue();
  });

  it('asks before leaving only when something waits for a save button, and names it', () => {
    const answers: boolean[] = [];
    const confirm = spyOn((component as any).confirmationService as ConfirmationService, 'confirm');
    component.confirmLeave().subscribe(leave => answers.push(leave));
    expect(answers).toEqual([true]);
    component.setUnsaved(['prices']);
    component.desserts = { dirty: true } as any;
    component.stockTiming.mode = 'at';
    component.driverTextSections['waiter'] = [{ key: 'a', title: 'נהלים', html: 'ישן' } as any];
    component.driverTextDrafts['a'] = 'חדש';
    expect(component.unsavedSubjects()).toEqual(['קינוחים', 'מחירים ועמלות', 'מלאי וקניות', 'מלצר וסיכום אירוע']);
    const refresh = new Event('beforeunload', { cancelable: true });
    component.onBeforeUnload(refresh as BeforeUnloadEvent);
    expect(refresh.defaultPrevented).toBeTrue();
    component.confirmLeave().subscribe(leave => answers.push(leave));
    expect(answers.length).toBe(1);
    confirm.calls.mostRecent().args[0].reject!();
    expect(answers).toEqual([true, false]);
  });

  it('opens the Tools page for an old link to a tools subject', () => {
    const navigate = spyOn(TestBed.inject(Router), 'navigate');
    (TestBed.inject(ActivatedRoute) as any).fragment = of('table-setting');
    component.ngOnInit();
    expect(navigate).toHaveBeenCalledWith(['/tools'], { queryParams: { tab: 'table-setting' }, replaceUrl: true });
  });

  it('saves a limit once, on leaving the field, and only when it changed', () => {
    const saves = () => http.match(r => r.method === 'PUT').length;
    component.guestWarningLimit = 900;
    component.saveGuestWarning();
    const request = http.expectOne(r => r.method === 'PUT');
    request.flush({ limit: 900 });
    component.saveGuestWarning();
    component.guestWarningLimit = null;
    component.saveGuestWarning();
    expect(component.guestWarningLimit as number | null).toBe(900);
    expect(saves()).toBe(0);
  });

  it('accepts no tablecloths at all as the default of a tray event', () => {
    component.trayTablecloths = 0;
    component.saveTrayTablecloths();
    const request = http.expectOne(r => r.method === 'PUT' && r.url.endsWith('/tray-tablecloths'));
    expect(request.request.body).toEqual({ quantity: 0 });
    request.flush({ quantity: 0 });
    component.trayTablecloths = null;
    component.saveTrayTablecloths();
    expect(component.trayTablecloths as number | null).toBe(0);
  });

  it('saves an edited row before deleting it, one request after the other', async () => {
    component.eventCategories = ['חתונה', 'ברית'];
    component.updateEventCategory(0);
    component.deleteEventCategory(0);
    await tick();
    const first = http.match(r => r.method !== 'GET');
    expect(first.map(r => r.request.method)).toEqual(['PUT']);
    first[0].flush({});
    await tick();
    expect(http.match(r => r.method !== 'GET').map(r => r.request.method)).toEqual(['DELETE']);
  });
});
