import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { BaseApiService } from '../core/services/base-api.service';
import { CalculationConfig, CalculationConfigResponse, CalculationUsage } from '../core/models/api.models';

/** Settings → חישובים: the numbers every event is calculated with. */
@Injectable({ providedIn: 'root' })
export class ApiCalculationSettingsService extends BaseApiService {
  load(): Observable<CalculationConfigResponse> {
    return this.get<CalculationConfigResponse>('/app-settings/calculations');
  }

  /** Which dishes the lists are connected to. */
  usage(): Observable<CalculationUsage> {
    return this.get<CalculationUsage>('/app-settings/calculations/usage');
  }

  /** menuLinks: only the menus whose calculation row was changed. */
  save(config: CalculationConfig, menuLinks: Record<number, string> = {}): Observable<CalculationConfigResponse> {
    return this.put<CalculationConfigResponse>('/app-settings/calculations', { ...config, menu_links: menuLinks });
  }
}
