import { ChangeDetectorRef, Component, EventEmitter, OnInit, Output } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Observable, firstValueFrom } from 'rxjs';
import { take } from 'rxjs/operators';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { TooltipModule } from 'primeng/tooltip';
import { MessageService } from 'primeng/api';
import { ApiLookupService } from '../../services/api-lookup.service';

/** Tools → "ברירות מחדל לפי סוג מנה": the list of the dish types themselves (was in Settings until 2026-12-30). */
@Component({
  selector: 'app-dish-types-list',
  standalone: true,
  imports: [CommonModule, FormsModule, ButtonModule, InputTextModule, TooltipModule],
  template: `
  <section class="dt" dir="rtl">
    <h3>רשימת סוגי המנות</h3>
    <p class="dt-hint">הסוגים שבוחרים בכרטיס המנה. שינוי שם משנה אותו גם במנות. סוג שיש בו מנות לא נמחק.</p>
    <div class="dt-items">
      <div class="dt-row" *ngFor="let type of types; let i = index; trackBy: byIndex">
        <input pInputText maxlength="255" [attr.aria-label]="'סוג מנה ' + type" [(ngModel)]="types[i]" (change)="update(i)" />
        <p-button icon="pi pi-trash" severity="danger" [text]="true" pTooltip="מחיקת השורה" ariaLabel="מחיקת השורה" (onClick)="remove(i)"></p-button>
      </div>
    </div>
    <div class="dt-row dt-add">
      <input pInputText maxlength="255" placeholder="הוספת סוג מנה" [(ngModel)]="newType" (keyup.enter)="add()" />
      <p-button label="הוספה" icon="pi pi-plus" [outlined]="true" (onClick)="add()" [disabled]="!newType.trim()"></p-button>
    </div>
  </section>`,
  styles: [`
    .dt { padding: 1.25rem 1.4rem; margin-bottom: 1rem; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--card-bg); }
    .dt-hint { margin: .3rem 0 .9rem; color: var(--muted-foreground); }
    .dt-items { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: .5rem 1rem; }
    .dt-row { display: flex; align-items: center; gap: .35rem; min-width: 0; }
    .dt-row input { flex: 1; min-width: 0; }
    .dt-add { gap: .75rem; max-width: 30rem; margin-top: .9rem; padding-top: .9rem; border-top: 1px dashed var(--border); }
  `]
})
export class DishTypesListComponent implements OnInit {
  /** The list changed on the server: the kits by dish type have to be read again. */
  @Output() readonly changed = new EventEmitter<void>();
  types: string[] = [];
  newType = '';
  /** Rows are changed by number, so changes run one after the other (leaving a row by its trash button). */
  private last: Promise<unknown> = Promise.resolve();

  constructor(
    private readonly lookups: ApiLookupService,
    private readonly messages: MessageService,
    private readonly cdr: ChangeDetectorRef,
  ) {}

  readonly byIndex = (index: number) => index;

  ngOnInit(): void { this.load(); }

  private load(): void {
    this.lookups.getAllLookupData().pipe(take(1)).subscribe({
      next: data => { this.types = [...(data['dish_types'] || [])]; this.cdr.markForCheck(); },
      error: () => this.messages.add({ severity: 'error', summary: 'טעינת סוגי המנות נכשלה' }),
    });
  }

  add(): void {
    const value = this.newType.trim();
    if (!value) return;
    this.change(() => this.lookups.addLookupValue('dish_types', value), 'לא ניתן להוסיף (אולי הסוג כבר קיים)', () => { this.newType = ''; });
  }

  update(index: number): void {
    const value = (this.types[index] || '').trim();
    if (!value) { this.load(); return; } // an emptied row goes back
    this.change(() => this.lookups.updateLookupValue('dish_types', index, value), 'לא עודכן',
      () => this.messages.add({ severity: 'success', summary: 'נשמר', detail: 'סוג המנה עודכן.' }));
  }

  remove(index: number): void {
    this.change(() => this.lookups.deleteLookupValue('dish_types', index), 'לא נמחק');
  }

  private change(call: () => Observable<unknown>, failure: string, done?: () => void): void {
    this.last = this.last.then(() => firstValueFrom(call())).then(
      () => { done?.(); this.load(); this.changed.emit(); },
      err => {
        this.messages.add({ severity: 'error', summary: failure, detail: typeof err?.error?.detail === 'string' ? err.error.detail : 'אפשר לנסות שוב.' });
        this.load();
      });
  }
}
