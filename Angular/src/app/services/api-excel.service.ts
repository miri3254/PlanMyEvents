import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';

export type ExcelGroupKey =
  'all' | 'products' | 'tools' | 'table_settings' | 'dishes' | 'menus' | 'desserts' | 'settings' | 'events';

export interface ExcelGroup {
  key: ExcelGroupKey;
  title: string;
  sheets: { title: string; hint: string }[];
}

export interface ExcelSheetResult {
  key: string;
  title: string;
  created: number;
  updated: number;
  unchanged: number;
  example_skipped: boolean;
  created_names: string[];
  updated_names: string[];
}

export interface ExcelMessage {
  sheet: string;
  row: number | null;
  column: string | null;
  message: string;
}

export interface ExcelImportResult {
  /** False for a check, and when the file has errors (then nothing at all was saved). */
  applied: boolean;
  sheets: ExcelSheetResult[];
  errors: ExcelMessage[];
  error_count: number;
  warnings: ExcelMessage[];
  warning_count: number;
  backup: string | null;
}

/** Excel templates and import. The server reads the file, so every rule is the same as in the screens. */
@Injectable({ providedIn: 'root' })
export class ApiExcelService {
  private readonly http = inject(HttpClient);
  private readonly url = `${environment.apiUrl}/excel`;

  getGroups(): Observable<ExcelGroup[]> {
    return this.http.get<ExcelGroup[]>(`${this.url}/groups`);
  }

  downloadTemplate(group: ExcelGroupKey): Observable<Blob> {
    return this.http.get(`${this.url}/template`, { params: { group }, responseType: 'blob' });
  }

  /** What the file would change, without saving anything. */
  check(file: File, group: ExcelGroupKey): Observable<ExcelImportResult> {
    return this.send(file, group, true);
  }

  import(file: File, group: ExcelGroupKey): Observable<ExcelImportResult> {
    return this.send(file, group, false);
  }

  private send(file: File, group: ExcelGroupKey, dryRun: boolean): Observable<ExcelImportResult> {
    return this.http.post<ExcelImportResult>(`${this.url}/import`, file, {
      params: new HttpParams().set('group', group).set('dry_run', dryRun),
      headers: { 'Content-Type': 'application/octet-stream' },
    });
  }
}
