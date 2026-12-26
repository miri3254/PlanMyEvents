import { Injectable } from '@angular/core';
import { ConfirmationService } from 'primeng/api';
import { catchError, forkJoin, map, Observable, of, take } from 'rxjs';
import { BaseApiService } from '../core/services/base-api.service';

export interface SaveCheck {
  kind: 'product' | 'tool' | 'dish' | 'menu';
  item_id?: number | null;
  name?: string;
  stock?: number | null;
  sub_category?: string;
}

/** Item 38: before saving, the server says what looks like a mistake (double name, unusual stock).
 *  The user decides; nothing is blocked, and a failed check never stops a save. */
@Injectable({ providedIn: 'root' })
export class ApiSaveCheckService extends BaseApiService {
  private checking = false;

  getStockWarning(): Observable<{ limit: number }> {
    return this.get<{ limit: number }>('/app-settings/stock-warning');
  }

  setStockWarning(limit: number): Observable<{ limit: number }> {
    return this.put<{ limit: number }>('/app-settings/stock-warning', { limit });
  }

  warnings(checks: SaveCheck[]): Observable<string[]> {
    if (!checks.length) return of([]);
    return forkJoin(checks.map(check =>
      this.get<{ warnings: string[] }>('/app-settings/save-check', check).pipe(
        map(result => result?.warnings || []),
        catchError(() => of<string[]>([]))
      )
    )).pipe(map(lists => lists.flat()));
  }

  /** Runs `save` at once when there is nothing to ask. A second click while checking is ignored. */
  confirmThen(confirmation: ConfirmationService, checks: SaveCheck[], save: () => void, cancelled?: () => void): void {
    if (this.checking) return;
    this.checking = true;
    this.warnings(checks).pipe(take(1)).subscribe(warnings => {
      this.checking = false;
      if (!warnings.length) {
        save();
        return;
      }
      const escape = (text: string) => text.replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]!));
      confirmation.confirm({
        header: 'לשמור בכל זאת?',
        message: warnings.map(escape).join('<br>'),
        icon: 'pi pi-exclamation-triangle',
        acceptLabel: 'לשמור בכל זאת',
        rejectLabel: 'חזרה לתיקון',
        accept: save,
        reject: () => cancelled?.(),
      });
    });
  }
}
