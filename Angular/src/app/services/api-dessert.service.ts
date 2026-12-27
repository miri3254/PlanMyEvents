import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { BaseApiService } from '../core/services/base-api.service';
import { DessertConfig, DessertSetPreview, EventCalculationSummary, EventDessertsUpdate } from '../core/models/api.models';

/** Desserts: the list and rules in Settings, and the choice of one event. */
@Injectable({ providedIn: 'root' })
export class ApiDessertService extends BaseApiService {
  getConfig(): Observable<DessertConfig> {
    return this.get<DessertConfig>('/app-settings/desserts');
  }

  saveConfig(config: DessertConfig): Observable<DessertConfig> {
    return this.put<DessertConfig>('/app-settings/desserts', config);
  }

  /** What each set gives for a number of guests, computed by the server before anything is saved. */
  preview(config: DessertConfig, guests: number): Observable<DessertSetPreview[]> {
    return this.post<DessertSetPreview[]>('/app-settings/desserts/preview', { config, guests });
  }

  updateEventDesserts(eventId: number, update: EventDessertsUpdate): Observable<EventCalculationSummary> {
    return this.put<EventCalculationSummary>(`/events/${eventId}/calculations/desserts`, update);
  }
}
