import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';

export interface BackupInfo {
  exists: boolean;
  size_bytes: number;
  size_mb: number;
  last_modified: string | null;
  last_auto_backup?: string | null;
  path: string;
}

export interface BackupFile {
  name: string;
  size_mb: number;
  created_at: string;
}

export interface RestoreResult {
  success: boolean;
  message: string;
  /** The data as it was just before the restore. */
  previous_backup: string;
}

@Injectable({
  providedIn: 'root'
})
export class BackupService {
  private apiUrl = `${environment.apiUrl}/backup`;

  constructor(private http: HttpClient) {}

  /**
   * קבלת מידע על קובץ מסד הנתונים
   */
  getBackupInfo(): Observable<BackupInfo> {
    return this.http.get<BackupInfo>(`${this.apiUrl}/info`);
  }

  /** The backups kept on this computer, newest first. */
  getBackups(): Observable<BackupFile[]> {
    return this.http.get<BackupFile[]>(this.apiUrl);
  }

  restore(name: string): Observable<RestoreResult> {
    return this.http.post<RestoreResult>(`${this.apiUrl}/restore`, { name });
  }

  restoreFile(file: File): Observable<RestoreResult> {
    return this.http.post<RestoreResult>(`${this.apiUrl}/restore-file`, file, {
      headers: { 'Content-Type': 'application/octet-stream' }
    });
  }

  /**
   * הורדת גיבוי של מסד הנתונים
   */
  downloadBackup(): void {
    // פתיחת חלון חדש להורדת הגיבוי
    const url = `${this.apiUrl}/download`;
    window.open(url, '_blank');
  }

  /**
   * הורדת גיבוי עם Blob (אלטרנטיבה)
   */
  downloadBackupAsBlob(): Observable<Blob> {
    return this.http.get(`${this.apiUrl}/download`, {
      responseType: 'blob'
    });
  }
}
