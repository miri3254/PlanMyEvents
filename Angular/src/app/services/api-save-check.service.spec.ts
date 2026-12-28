import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ApiSaveCheckService } from './api-save-check.service';
import { apiErrorMessage } from '../core/utils/api-error.util';

describe('ApiSaveCheckService', () => {
  let service: ApiSaveCheckService;
  let http: HttpTestingController;
  let confirmation: any;
  let save: jasmine.Spy;
  const checks = [{ kind: 'product' as const, name: 'קמח', stock: 5 }];
  const answer = () => http.expectOne(r => r.url.endsWith('/app-settings/save-check'));

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    service = TestBed.inject(ApiSaveCheckService);
    http = TestBed.inject(HttpTestingController);
    confirmation = { confirm: jasmine.createSpy('confirm') };
    save = jasmine.createSpy('save');
  });
  afterEach(() => http.verify());

  it('saves at once when there is nothing to ask', () => {
    service.confirmThen(confirmation, checks, save);
    const request = answer();
    expect(request.request.params.get('name')).toBe('קמח');
    request.flush({ warnings: [] });
    expect(save).toHaveBeenCalledTimes(1);
    expect(confirmation.confirm).not.toHaveBeenCalled();
  });

  it('asks on a warning and saves only after the user agrees', () => {
    service.confirmThen(confirmation, checks, save);
    answer().flush({ warnings: ['כבר קיים <b>מוצר</b>'] });
    expect(save).not.toHaveBeenCalled();
    const asked = confirmation.confirm.calls.mostRecent().args[0];
    expect(asked.message).toBe('כבר קיים &lt;b&gt;מוצר&lt;/b&gt;');
    asked.accept();
    expect(save).toHaveBeenCalledTimes(1);
  });

  it('never blocks a save when the check fails, and ignores a second click meanwhile', () => {
    service.confirmThen(confirmation, checks, save);
    service.confirmThen(confirmation, checks, save);
    answer().flush('x', { status: 500, statusText: 'Server Error' });
    expect(save).toHaveBeenCalledTimes(1);
  });

  it('shows the server text, never the browser message', () => {
    expect(apiErrorMessage({ error: { detail: 'יש למלא שם.' } }, 'נכשל')).toBe('יש למלא שם.');
    expect(apiErrorMessage({ status: 500, message: 'Http failure response for x' }, 'נכשל')).toBe('נכשל');
    expect(apiErrorMessage({ status: 0, message: 'Unknown Error' }, 'נכשל')).toContain('המערכת לא מגיבה');
  });
});
