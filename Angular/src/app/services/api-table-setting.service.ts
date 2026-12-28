import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { BaseApiService } from '../core/services/base-api.service';
import { TableSettingGroup, TableSettingItem, TableSettingKind, TableSettingProfile } from '../models/menu.model';

/** Per-guest tool sets: table setting (disposable / real) and the spare disposables of tray menus. */
@Injectable({ providedIn: 'root' })
export class ApiTableSettingService extends BaseApiService {
  list(): Observable<TableSettingKind[]> {
    return this.get<TableSettingKind[]>('/table-settings');
  }

  create(kind: { name: string; group: TableSettingGroup; items: TableSettingItem[] }): Observable<TableSettingKind> {
    return this.post<TableSettingKind>('/table-settings', kind);
  }

  update(id: number, changes: { name?: string; items?: TableSettingItem[]; is_default?: true; default_profiles?: TableSettingProfile[] }): Observable<TableSettingKind> {
    return this.put<TableSettingKind>(`/table-settings/${id}`, changes);
  }

  remove(id: number): Observable<unknown> {
    return this.delete(`/table-settings/${id}`);
  }
}
