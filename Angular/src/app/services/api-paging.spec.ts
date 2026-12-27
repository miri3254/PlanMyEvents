import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ApiEventService } from './api-event.service';
import { ApiToolService } from './api-tool.service';

describe('lists longer than one page', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  const answer = (path: string, skip: number, count: number, total: number) => {
    const request = http.expectOne(r => r.url.endsWith(path) && r.params.get('skip') === String(skip) && r.params.get('limit') === '200');
    request.flush({ items: Array.from({ length: count }, (_, i) => ({ id: skip + i })), total, skip, limit: 200 });
  };

  it('loads every event', () => {
    let ids: number[] = [];
    TestBed.inject(ApiEventService).getEvents().subscribe(page => ids = page.items.map(e => e.id));
    answer('/events', 0, 200, 265);
    answer('/events', 200, 65, 265);
    expect(ids.length).toBe(265);
    expect(new Set(ids).size).toBe(265);
  });

  it('loads every tool, and an empty list without a second request', () => {
    let count = -1;
    TestBed.inject(ApiToolService).getTools().subscribe(page => count = page.items.length);
    answer('/tools', 0, 0, 0);
    expect(count).toBe(0);
    TestBed.inject(ApiToolService).getAllTools().subscribe(tools => count = tools.length);
    answer('/tools', 0, 200, 201);
    answer('/tools', 200, 1, 201);
    expect(count).toBe(201);
  });

  it('asks for only the rows a caller wants', () => {
    TestBed.inject(ApiEventService).getEvents({ limit: 5 }).subscribe();
    const request = http.expectOne(r => r.url.endsWith('/events') && r.params.get('limit') === '5');
    request.flush({ items: [], total: 30, skip: 0, limit: 5 });
  });

  it('returns the stock of a deleted event only when asked', () => {
    const events = TestBed.inject(ApiEventService);
    events.deleteEvent(7).subscribe();
    http.expectOne(r => r.method === 'DELETE' && r.url.endsWith('/events/7')).flush(null);
    events.deleteEvent(7, true).subscribe();
    http.expectOne(r => r.method === 'DELETE' && r.url.endsWith('/events/7?restore_stock=true')).flush(null);
  });
});
