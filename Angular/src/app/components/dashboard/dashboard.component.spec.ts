import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { Subject, of, throwError } from 'rxjs';

import { DashboardComponent } from './dashboard';
import { ApiDashboardService } from '../../services/api-dashboard.service';

const finished = (id: number) => ({
  event_id: id, event_name: `אירוע ${id}`, event_date: '2026-12-14T19:00:00', guest_count: 10, revenue: 100,
  total_cost: 40, gross_profit: 60, profit_margin_percent: 60
});
const profitability = (overrides = {}) => ({
  period_label: 'החודש האחרון', total_events: 1, completed_events: 1, total_guests: 10, total_revenue: 100, total_cost: 40,
  total_profit: 60, profit_margin_percent: 60, revenue_vs_last_period: null, profit_vs_last_period: null,
  events_profitability: [finished(1)], monthly_trends: [], ...overrides
}) as any;

describe('DashboardComponent', () => {
  let fixture: ComponentFixture<DashboardComponent>;
  let api: jasmine.SpyObj<ApiDashboardService>;
  const page = () => fixture.nativeElement as HTMLElement;
  const start = () => { fixture = TestBed.createComponent(DashboardComponent); fixture.detectChanges(); };

  beforeEach(async () => {
    api = jasmine.createSpyObj('ApiDashboardService', ['getProfitabilityDashboard', 'getInventorySummary', 'getUpcomingEvents']);
    api.getProfitabilityDashboard.and.returnValue(of(profitability()));
    api.getInventorySummary.and.returnValue(of({ total_products: 0 } as any));
    api.getUpcomingEvents.and.returnValue(of([{ id: 4, name: 'חתונה', date: '2026-12-29T19:00:00', status: 'מאושר' }] as any));
    await TestBed.configureTestingModule({
      imports: [DashboardComponent, NoopAnimationsModule],
      providers: [provideRouter([]), { provide: ApiDashboardService, useValue: api }]
    }).compileComponents();
  });

  it('links to addresses the events page opens', () => {
    api.getProfitabilityDashboard.and.returnValue(of(profitability({
      events_profitability: [finished(1), finished(2)], most_profitable_event: finished(1), highest_margin_event: finished(2)
    })));
    start();
    const hrefs = [...page().querySelectorAll('a')].map(a => a.getAttribute('href')!);
    expect(hrefs.filter(h => h.startsWith('/events/'))).toEqual([]);
    expect(page().querySelector('.cta')!.getAttribute('href')).toBe('/events?createEvent=1');
    expect(page().querySelector('.ev-link')!.getAttribute('href')).toBe('/events?openEvent=1');
    expect(page().querySelector('.tl-item')!.getAttribute('href')).toBe('/events?openEvent=4');
    expect(page().querySelectorAll('.hl')[1].getAttribute('href')).toBe('/events?openEvent=2');
  });

  it('shows no change when there is nothing to compare to', () => {
    start();
    expect(page().querySelector('.delta')).toBeNull();
  });

  it('one failing part keeps the others and says so', () => {
    api.getInventorySummary.and.returnValue(throwError(() => new Error('x')));
    start();
    expect(page().querySelector('.load-error')).not.toBeNull();
    expect(page().querySelectorAll('.tl-item').length).toBe(1);
    expect(page().querySelectorAll('.kpi').length).toBe(4);
  });

  it('a late answer of another period is dropped', () => {
    start();
    const slow = new Subject<any>();
    api.getProfitabilityDashboard.and.returnValues(slow, of(profitability({ period_label: 'שנה אחרונה' })));
    fixture.componentInstance.onPeriodChange();
    fixture.componentInstance.onPeriodChange();
    slow.next(profitability({ period_label: '3 החודשים האחרונים' }));
    slow.complete();
    expect(fixture.componentInstance.profitability!.period_label).toBe('שנה אחרונה');
  });

  it('writes a loss with the minus before the number', () => {
    start();
    expect(fixture.componentInstance.formatCurrency(-1500)).toBe('\u2066-₪1,500\u2069');
    expect(fixture.componentInstance.formatPercent(-12)).toBe('\u2066-12.0%\u2069');
  });
});
