import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';

export type DeleteAllKind = 'products' | 'tools' | 'dishes' | 'menus' | 'events' | 'serving_templates' | 'table_settings';

/** A row that stays because something still uses it. */
export interface KeptRow {
  name: string;
  used_in: string;
}

export interface DeleteAllPreview {
  /** How many rows would be deleted. */
  count: number;
  kept: KeptRow[];
  /** Events that did not take place yet and whose stock already went down. */
  took_stock: number;
}

export interface DeleteAllResult {
  deleted: number;
  kept: KeptRow[];
  backup: string | null;
}

/** Emptying one table, or the whole system. The server makes a backup before every deletion. */
@Injectable({ providedIn: 'root' })
export class ApiDeleteAllService {
  private readonly http = inject(HttpClient);
  private readonly url = `${environment.apiUrl}/delete-all`;

  preview(kind: DeleteAllKind): Observable<DeleteAllPreview> {
    return this.http.get<DeleteAllPreview>(`${this.url}/${kind}`);
  }

  deleteTable(kind: DeleteAllKind, restoreStock: boolean): Observable<DeleteAllResult> {
    return this.http.post<DeleteAllResult>(`${this.url}/${kind}`, { restore_stock: restoreStock });
  }

  deleteEverything(resetSettings: boolean): Observable<{ backup: string | null }> {
    return this.http.post<{ backup: string | null }>(this.url, { reset_settings: resetSettings });
  }
}
