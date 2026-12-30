import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { BackupFile, BackupInfo, BackupService, RestoreResult } from '../../services/backup.service';
import { Observable } from 'rxjs';
import { ButtonModule } from 'primeng/button';
import { CardModule } from 'primeng/card';
import { ToastModule } from 'primeng/toast';
import { ConfirmDialogModule } from 'primeng/confirmdialog';
import { ConfirmationService, MessageService } from 'primeng/api';
import { apiErrorMessage } from '../../core/utils/api-error.util';

@Component({
  selector: 'app-backup',
  standalone: true,
  imports: [
    CommonModule,
    ButtonModule,
    CardModule,
    ToastModule,
    ConfirmDialogModule
  ],
  providers: [MessageService, ConfirmationService],
  template: `
    <div class="backup-container" dir="rtl">
      <div class="page-header">
        <div class="page-icon">
          <i class="pi pi-download"></i>
        </div>
        <div class="page-title">
          <h1>גיבוי נתונים</h1>
          <p>שמירת עותק של כל נתוני המערכת, וחזרה לעותק שנשמר</p>
        </div>
      </div>

      <p-card>
        
        <div class="backup-info" *ngIf="backupInfo && backupInfo.exists">
          <div class="info-row">
            <i class="pi pi-database"></i>
            <span><strong>גודל הנתונים:</strong> {{ backupInfo.size_mb }} MB</span>
          </div>
          <div class="info-row" *ngIf="backupInfo.last_modified">
            <i class="pi pi-clock"></i>
            <span><strong>עודכן לאחרונה:</strong> {{ backupInfo.last_modified | date:'dd/MM/yyyy HH:mm' }}</span>
          </div>
          <div class="info-row" *ngIf="backupInfo.last_auto_backup">
            <i class="pi pi-shield"></i>
            <span><strong>גיבוי אוטומטי אחרון:</strong> {{ backupInfo.last_auto_backup | date:'dd/MM/yyyy HH:mm' }}</span>
          </div>
        </div>

        <div class="backup-actions">
          <p-button 
            label="הורד גיבוי"
            icon="pi pi-cloud-download"
            (onClick)="downloadBackup()"
            [loading]="isDownloading"
            [raised]="true"
            severity="success">
          </p-button>

          <p-button 
            label="רענן מידע"
            icon="pi pi-refresh"
            (onClick)="refreshInfo()"
            [loading]="isLoading"
            severity="secondary"
            [outlined]="true">
          </p-button>
        </div>

        <ng-template pTemplate="footer">
          <div class="backup-note">
            <i class="pi pi-info-circle"></i>
            <p>
              הגיבוי כולל את כל הנתונים במערכת: אירועים, מנות, מוצרים וכלים.
              בכל יום שעובדים במערכת נשמר גיבוי אוטומטי במחשב הזה, והוא מופיע ברשימה שלמטה. כמה גיבויים אוטומטיים נשמרים קובעים בהגדרות. כדי לפתוח את התיקייה: תפריט "קובץ" ← "פתיחת תיקיית הגיבויים".
              מומלץ להוריד מדי פעם גיבוי ולשמור אותו גם מחוץ למחשב.
            </p>
          </div>
        </ng-template>
      </p-card>

      <p-card styleClass="restore-card">
        <h2>שחזור מגיבוי</h2>
        <p>שחזור מחזיר את כל המערכת למצב שהיה בזמן הגיבוי. לפני השחזור נשמר גיבוי של המצב הנוכחי, כך שתמיד אפשר לחזור אליו.</p>

        <p *ngIf="backups && !backups.length">עדיין אין גיבויים במחשב הזה.</p>
        <ul class="backup-list" *ngIf="backups?.length">
          <li *ngFor="let backup of shownBackups">
            <span class="backup-when">
              <strong>{{ backup.created_at | date:'EEEE dd/MM/yyyy HH:mm' }}</strong>
              <small>{{ backupKind(backup.name) }} · {{ backup.size_mb }} MB</small>
            </span>
            <p-button label="שחזור" icon="pi pi-replay" size="small" [outlined]="true" [disabled]="isRestoring"
              [ariaLabel]="'שחזור הגיבוי מ־' + (backup.created_at | date:'dd/MM/yyyy HH:mm')" (onClick)="confirmRestore(backup)"></p-button>
          </li>
        </ul>
        <p-button *ngIf="!showAll && (backups?.length || 0) > shownBackups.length" [label]="'הצגת כל הגיבויים (' + backups!.length + ')'"
          size="small" [text]="true" (onClick)="showAll = true"></p-button>

        <div class="restore-file">
          <span>יש גיבוי שהורד ונשמר במקום אחר?</span>
          <input #fileInput type="file" accept=".db" hidden aria-label="קובץ גיבוי" (change)="onFileChosen(fileInput)">
          <p-button label="שחזור מקובץ" icon="pi pi-upload" size="small" [outlined]="true" [loading]="isRestoring"
            (onClick)="fileInput.click()"></p-button>
        </div>
      </p-card>

      <p-confirmDialog [style]="{ width: '460px' }"></p-confirmDialog>
      <p-toast position="top-center" />
    </div>
  `,
  styles: [`
    .backup-container {
      // page padding / width come from the app shell (app.scss)
      direction: rtl;
    }

    .backup-info {
      margin: 1.5rem 0;
      padding: 1.25rem;
      background-color: var(--surface-subtle);
      border-radius: var(--radius-xs);
      border-right: 4px solid var(--primary);

      .info-row {
        display: flex;
        align-items: center;
        gap: 0.75rem;
        margin: 0.75rem 0;
        font-size: 0.95rem;

        i {
          color: var(--primary);
          font-size: 1.1rem;
        }

        &:first-child {
          margin-top: 0;
        }

        &:last-child {
          margin-bottom: 0;
        }
      }
    }

    .backup-actions {
      display: flex;
      gap: 1rem;
      margin: 1.5rem 0;
      flex-wrap: wrap;

      ::ng-deep p-button {
        flex: 1;
        min-width: 160px;

        button {
          width: 100%;
        }
      }
    }

    .backup-note {
      display: flex;
      gap: 1rem;
      padding: 1.25rem;
      background-color: var(--info-soft);
      border-radius: var(--radius-xs);
      align-items: flex-start;

      i {
        color: var(--info-dark);
        flex-shrink: 0;
        font-size: 1.3rem;
        margin-top: 0.15rem;
      }

      p {
        margin: 0;
        font-size: 0.9rem;
        color: var(--foreground);
        line-height: 1.6;
      }
    }

    :host ::ng-deep .restore-card { margin-top: 1.5rem; }

    .backup-list {
      list-style: none;
      margin: 1rem 0;
      padding: 0;

      li {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 1rem;
        padding: 0.6rem 0;
        border-bottom: 1px solid var(--border);
      }
    }

    .backup-when {
      display: grid;

      small { color: var(--muted-foreground); }
    }

    .restore-file {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.75rem;
      margin-top: 1rem;
    }

    @media (max-width: 600px) {
      .backup-actions {
        flex-direction: column;

        ::ng-deep p-button {
          width: 100%;
        }
      }
    }
  `]
})
export class BackupComponent implements OnInit {
  backupInfo: BackupInfo | null = null;
  isLoading = false;
  isDownloading = false;
  isRestoring = false;
  backups: BackupFile[] | null = null;
  showAll = false;

  constructor(
    private backupService: BackupService,
    private messageService: MessageService,
    private confirmationService: ConfirmationService
  ) {}

  ngOnInit(): void {
    this.refreshInfo();
  }

  loadBackupInfo(): void {
    this.isLoading = true;
    this.backupService.getBackupInfo().subscribe({
      next: (info) => {
        this.backupInfo = info;
        this.isLoading = false;
      },
      error: (error) => {
        console.error('שגיאה בטעינת מידע גיבוי:', error);
        this.messageService.add({
          severity: 'error',
          summary: 'שגיאה',
          detail: 'לא ניתן לטעון מידע על הגיבוי'
        });
        this.isLoading = false;
      }
    });
  }

  refreshInfo(): void {
    this.loadBackupInfo();
    this.loadBackups();
  }

  get shownBackups(): BackupFile[] {
    return this.showAll ? this.backups || [] : (this.backups || []).slice(0, 5);
  }

  backupKind(name: string): string {
    if (name.startsWith('before_restore')) return 'נשמר לפני שחזור';
    if (name.startsWith('before_delete')) return 'נשמר לפני מחיקת נתונים';
    if (name.startsWith('before_import')) return 'נשמר לפני ייבוא מאקסל';
    if (name.includes('before')) return 'נשמר לפני עדכון גרסה';
    return name.startsWith('auto_') ? 'גיבוי אוטומטי' : 'גיבוי ידני';
  }

  loadBackups(): void {
    this.backupService.getBackups().subscribe({
      next: backups => (this.backups = backups),
      error: error => this.showError('רשימת הגיבויים לא נטענה', error),
    });
  }

  confirmRestore(backup: BackupFile): void {
    const when = new Date(backup.created_at).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' });
    this.askRestore(`הגיבוי מ־${when}`, () => this.backupService.restore(backup.name));
  }

  onFileChosen(input: HTMLInputElement): void {
    const file = input.files?.[0];
    input.value = ''; // the same file can be chosen again
    if (file) this.askRestore(`הקובץ ${file.name}`, () => this.backupService.restoreFile(file));
  }

  private askRestore(what: string, restore: () => Observable<RestoreResult>): void {
    this.confirmationService.confirm({
      header: 'שחזור מגיבוי',
      message: `כל הנתונים יוחלפו לפי ${what}. מה שנוסף או השתנה מאז לא יופיע במערכת. גיבוי של המצב הנוכחי יישמר ברשימה.`,
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'שחזור',
      rejectLabel: 'ביטול',
      rejectButtonStyleClass: 'p-button-secondary p-button-outlined',
      accept: () => {
        this.isRestoring = true;
        restore().subscribe({
          next: result => {
            this.isRestoring = false;
            this.messageService.add({ severity: 'success', summary: result.message, detail: 'המצב שהיה לפני השחזור נשמר ברשימת הגיבויים.', life: 8000 });
            this.refreshInfo();
          },
          error: error => {
            this.isRestoring = false;
            this.showError('השחזור לא בוצע', error);
          },
        });
      },
    });
  }

  private showError(summary: string, error: unknown): void {
    this.messageService.add({ severity: 'error', summary, detail: apiErrorMessage(error, 'יש לנסות שוב.'), life: 9000 });
  }

  downloadBackup(): void {
    this.isDownloading = true;
    
    // שימוש ב-Blob download לקובץ בינארי
    this.backupService.downloadBackupAsBlob().subscribe({
      next: (blob) => {
        // יצירת URL זמני לקובץ
        const url = window.URL.createObjectURL(blob);
        
        // יצירת קישור זמני והורדה
        const link = document.createElement('a');
        link.href = url;
        
        // שם הקובץ עם חותמת זמן
        const timestamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, -5);
        link.download = `planmyevents_backup_${timestamp}.db`;
        
        // לחיצה על הקישור (הורדה)
        document.body.appendChild(link);
        link.click();
        
        // ניקוי
        document.body.removeChild(link);
        window.URL.revokeObjectURL(url);
        
        this.messageService.add({
          severity: 'success',
          summary: 'הצלחה!',
          detail: 'הגיבוי הורד בהצלחה'
        });
        
        this.isDownloading = false;
      },
      error: (error) => {
        console.error('שגיאה בהורדת גיבוי:', error);
        this.messageService.add({
          severity: 'error',
          summary: 'שגיאה',
          detail: 'לא ניתן להוריד את הגיבוי'
        });
        this.isDownloading = false;
      }
    });
  }
}
