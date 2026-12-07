import { Component, Input } from '@angular/core';
import { CommonModule } from '@angular/common';

@Component({
  selector: 'app-loading-overlay',
  standalone: true,
  imports: [CommonModule],
  template: `
    <div *ngIf="visible" class="loading-overlay" role="status" aria-live="polite" aria-label="טוען נתונים">
      <div class="loading-spinner" aria-hidden="true"></div>
    </div>
  `,
  styles: [`
    .loading-overlay {
      position: fixed;
      inset: 0;
      z-index: 10000;
      display: grid;
      place-items: center;
      background: color-mix(in srgb, var(--background) 78%, transparent);
      backdrop-filter: blur(2px);
    }

    .loading-spinner {
      width: 88px;
      height: 88px;
      border: 8px solid var(--primary-tint-strong);
      border-top-color: var(--primary);
      border-right-color: var(--primary-dark);
      border-radius: 50%;
      box-shadow: var(--shadow-glow);
      animation: loading-spin 0.8s linear infinite;
    }

    @keyframes loading-spin { to { transform: rotate(360deg); } }

    @media (prefers-reduced-motion: reduce) {
      .loading-spinner { animation-duration: 1.8s; }
    }
  `]
})
export class LoadingOverlayComponent {
  @Input() visible = false;
}
