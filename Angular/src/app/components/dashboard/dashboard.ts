import { Component, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { CardModule } from 'primeng/card';
import { TagModule } from 'primeng/tag';
import { ChartModule } from 'primeng/chart';
import { PanelModule } from 'primeng/panel';
import { DividerModule } from 'primeng/divider';
import { BadgeModule } from 'primeng/badge';
import { RippleModule } from 'primeng/ripple';
import { TooltipModule } from 'primeng/tooltip';
import { ProgressBarModule } from 'primeng/progressbar';
import { TableModule } from 'primeng/table';
import { SelectButtonModule } from 'primeng/selectbutton';
import { FormsModule } from '@angular/forms';
import { Observable, catchError, forkJoin, of } from 'rxjs';

import { ApiDashboardService } from '../../services/api-dashboard.service';
import {
  ProfitabilityDashboard,
  InventorySummary,
  UpcomingEvent
} from '../../core/models/api.models';

/** Reads a design token from styles.scss so charts follow the global palette (and dark mode). */
function token(name: string, fallback: string): string {
  if (typeof document === 'undefined') return fallback;
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [
    CommonModule,
    RouterModule,
    FormsModule,
    ButtonModule,
    CardModule,
    TagModule,
    ChartModule,
    PanelModule,
    DividerModule,
    BadgeModule,
    RippleModule,
    TooltipModule,
    ProgressBarModule,
    TableModule,
    SelectButtonModule
  ],
  templateUrl: './dashboard.html',
  styleUrl: './dashboard.scss'
})
export class DashboardComponent implements OnInit {
  private dashboardService = inject(ApiDashboardService);
  
  // Expose Math to template
  Math = Math;

  // Loading states
  loading = true;
  loadFailed = false;
  private lastRequest = 0;
  
  // Period selection
  selectedPeriod = 1;
  periodOptions = [
    { label: 'חודש', value: 1 },
    { label: '3 חודשים', value: 3 },
    { label: '6 חודשים', value: 6 },
    { label: 'שנה', value: 12 }
  ];

  // Profitability data
  profitability: ProfitabilityDashboard | null = null;
  
  // Inventory
  inventory: InventorySummary | null = null;
  
  today = new Date();

  // Upcoming events
  upcomingEvents: UpcomingEvent[] = [];
  
  // Charts
  revenueChartData: any;
  revenueChartOptions: any;
  expenseChartData: any;
  expenseChartOptions: any;
  profitTrendChartData: any;
  profitTrendChartOptions: any;

  // Quick actions
  quickActions: { label: string; icon: string; route: string; queryParams?: Record<string, number>; description: string; color: string }[] = [
    {
      label: 'אירוע חדש',
      icon: 'pi pi-plus',
      route: '/events',
      queryParams: { createEvent: 1 },
      description: 'צור אירוע חדש',
      color: 'success' as const
    },
    {
      label: 'ניהול אירועים',
      icon: 'pi pi-calendar',
      route: '/events',
      description: 'צפה באירועים קיימים',
      color: 'info' as const
    },
    {
      label: 'ניהול מוצרים',
      icon: 'pi pi-box',
      route: '/products',
      description: 'נהל מלאי מוצרים',
      color: 'warn' as const
    },
    {
      label: 'ניהול מנות',
      icon: 'pi pi-star',
      route: '/dishes',
      description: 'ערוך מנות קיימות',
      color: 'secondary' as const
    }
  ];

  ngOnInit(): void {
    this.initializeCharts();
    this.loadDashboardData();
  }

  loadDashboardData(): void {
    this.loading = true;
    this.today = new Date();
    const request = ++this.lastRequest;

    // Each part stands alone: one that fails does not empty the others.
    forkJoin({
      profitability: this.orNull(this.dashboardService.getProfitabilityDashboard(this.selectedPeriod)),
      inventory: this.orNull(this.dashboardService.getInventorySummary()),
      upcoming: this.orNull(this.dashboardService.getUpcomingEvents())
    }).subscribe(data => {
      this.inventory = data.inventory ?? this.inventory;
      this.upcomingEvents = data.upcoming ?? this.upcomingEvents;
      if (request !== this.lastRequest) return; // another period was chosen meanwhile
      this.setProfitability(data.profitability);
      this.loadFailed = !data.profitability || !data.inventory || !data.upcoming;
      this.loading = false;
    });
  }

  onPeriodChange(): void {
    this.loading = true;
    const request = ++this.lastRequest;
    this.orNull(this.dashboardService.getProfitabilityDashboard(this.selectedPeriod)).subscribe(data => {
      if (request !== this.lastRequest) return;
      this.setProfitability(data);
      this.loadFailed = !data || !this.inventory;
      this.loading = false;
    });
  }

  /** Without an answer the numbers are cleared: those of another period must not stay under the chosen one. */
  private setProfitability(data: ProfitabilityDashboard | null): void {
    this.profitability = data;
    this.updateCharts();
  }

  private orNull<T>(source: Observable<T>): Observable<T | null> {
    return source.pipe(catchError(err => {
      console.error('Failed to load dashboard data:', err);
      return of(null);
    }));
  }

  initializeCharts(): void {
    const font = { family: "'Heebo', 'Segoe UI', sans-serif", size: 12 };
    const money = (value: number) => this.formatCurrency(value);
    const muted = token('--muted-foreground', '#78716c');
    const subtle = token('--subtle-foreground', '#a8a29e');
    this.revenueChartOptions = {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      layout: { padding: { left: 16 } },
      plugins: {
        legend: { display: false }, // drawn in the template: the canvas one overlaps in RTL
        tooltip: {
          rtl: true,
          backgroundColor: '#1c1917',
          padding: 12,
          cornerRadius: 10,
          titleFont: { ...font, weight: '700' },
          bodyFont: font,
          callbacks: { label: (ctx: any) => ` ${ctx.dataset.label}: ${money(ctx.raw || 0)}` }
        }
      },
      scales: {
        x: {
          reverse: true, // right to left, like the page
          grid: { display: false },
          border: { display: false },
          ticks: {
            color: subtle,
            font,
            // On a phone only the month: with the year the last name is cut off.
            callback(this: any, _: unknown, index: number) {
              const label = String(this.chart.data.labels?.[index] ?? '');
              return this.chart.width < 420 ? label.split(' ')[0] : label;
            }
          }
        },
        y: {
          beginAtZero: true,
          position: 'right',
          border: { display: false },
          grid: { color: token('--border', '#ebe5dc') },
          ticks: { color: subtle, font, maxTicksLimit: 6, callback: (v: number) => money(v) }
        }
      }
    };

    this.expenseChartOptions = {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: 'bottom', labels: { usePointStyle: true, color: muted, font } } }
    };
    this.profitTrendChartOptions = this.revenueChartOptions;
  }

  updateCharts(): void {
    if (!this.profitability) return;

    const trends = this.profitability.monthly_trends || [];
    const primary = token('--primary', '#f97316');
    const success = token('--success-dark', '#16a34a');
    const neutral = token('--border-strong', '#d6d0c8');
    this.revenueChartData = {
      labels: trends.map(t => t.month_name),
      datasets: [
        // Bars are laid from the left, so the first one read (income) comes last.
        {
          type: 'bar',
          label: 'עלויות',
          data: trends.map(t => t.total_cost),
          backgroundColor: neutral,
          hoverBackgroundColor: token('--muted-foreground', '#78716c'),
          borderRadius: 8,
          maxBarThickness: 28,
          order: 2
        },
        {
          type: 'bar',
          label: 'הכנסות',
          data: trends.map(t => t.total_revenue),
          backgroundColor: primary,
          hoverBackgroundColor: token('--primary-dark', '#ea580c'),
          borderRadius: 8,
          maxBarThickness: 28,
          order: 3
        },
        {
          type: 'line',
          label: 'רווח',
          data: trends.map(t => t.gross_profit),
          borderColor: success,
          backgroundColor: success,
          borderWidth: 3,
          pointRadius: 4,
          pointHoverRadius: 6,
          pointBackgroundColor: token('--card-bg', '#fff'),
          pointBorderWidth: 2,
          tension: 0.35,
          order: 1
        }
      ]
    };

    const expenses = this.profitability.expense_by_category || [];
    this.expenseChartData = {
      labels: expenses.map(e => e.category),
      datasets: [{ data: expenses.map(e => e.amount), backgroundColor: expenses.map(e => e.color || neutral) }]
    };
    this.profitTrendChartData = this.revenueChartData;
  }

  get greeting(): string {
    const h = new Date().getHours();
    if (h < 5) return 'לילה טוב';
    if (h < 12) return 'בוקר טוב';
    if (h < 17) return 'צהריים טובים';
    if (h < 21) return 'ערב טוב';
    return 'לילה טוב';
  }

  get isNight(): boolean {
    const h = new Date().getHours();
    return h < 5 || h >= 17;
  }

  get trendLabel(): string {
    const months = this.profitability?.monthly_trends?.length || 0;
    if (months <= 1) return 'לפי חודש';
    return months === 2 ? 'לפי חודש, בחודשיים האחרונים' : `לפי חודש, ב־${months} החודשים האחרונים`;
  }

  get finishedEventsLabel(): string {
    const count = this.profitability?.events_profitability?.length || 0;
    return count === 1 ? 'אירוע אחד שהסתיים בתקופה' : `${count} אירועים שהסתיימו בתקופה`;
  }

  get hasTrendData(): boolean {
    return (this.profitability?.monthly_trends || []).some(t => t.total_revenue || t.total_cost || t.gross_profit);
  }

  get hasRevenue(): boolean {
    return (this.profitability?.total_revenue || 0) > 0;
  }

  /** Below zero first, then empty, then low. */
  get lowStockItems() {
    const out = [...(this.inventory?.out_of_stock_items || [])].sort((a, b) => (a.quantity_in_stock ?? 0) - (b.quantity_in_stock ?? 0));
    const items = [...out, ...(this.inventory?.low_stock_items || [])];
    return items.slice(0, 4);
  }

  clampPercent(value: number): number {
    return Math.max(0, Math.min(100, value || 0));
  }

  getMarginLabel(margin: number): string {
    if (margin >= 20) return 'טוב';
    if (margin >= 10) return 'סביר';
    return 'נמוך';
  }

  getDaysUntilLabel(date: string): string {
    const start = new Date(); start.setHours(0, 0, 0, 0);
    const d = new Date(date); d.setHours(0, 0, 0, 0);
    const days = Math.round((d.getTime() - start.getTime()) / 86400000);
    if (days <= 0) return 'היום';
    if (days === 1) return 'מחר';
    if (days === 2) return 'בעוד יומיים';
    return `בעוד ${days} ימים`;
  }

  // Helper methods
  formatCurrency(value: number): string {
    const rounded = Math.round(value || 0);
    const text = '₪' + Math.abs(rounded).toLocaleString('he-IL');
    return rounded < 0 ? this.minus(text) : text;
  }

  formatPercent(value: number): string {
    const text = Math.abs(value || 0).toFixed(1) + '%';
    return value < 0 ? this.minus(text) : text;
  }

  /** The LTR marks keep the minus before the number inside Hebrew text. */
  private minus(text: string): string {
    return `\u2066-${text}\u2069`;
  }

  getChangeIcon(value: number): string {
    if (value > 0) return 'pi pi-arrow-up';
    if (value < 0) return 'pi pi-arrow-down';
    return 'pi pi-minus';
  }

  getChangeClass(value: number, positive: boolean = true): string {
    if (value > 0) return positive ? 'text-green-500' : 'text-red-500';
    if (value < 0) return positive ? 'text-red-500' : 'text-green-500';
    return 'text-gray-500';
  }

  getProfitClass(profit: number): string {
    if (profit > 0) return 'text-green-600';
    if (profit < 0) return 'text-red-600';
    return 'text-gray-600';
  }

  getMarginSeverity(margin: number): 'success' | 'info' | 'warn' | 'danger' | 'secondary' {
    if (margin >= 30) return 'success';
    if (margin >= 20) return 'info';
    if (margin >= 10) return 'warn';
    return 'danger';
  }

  getStatusSeverity(status: string): 'success' | 'info' | 'warn' | 'danger' | 'secondary' {
    switch (status) {
      case 'מאושר': return 'success';
      case 'הסתיים': return 'info';
      case 'מחכה לאישור': return 'warn';
      case 'בוטל': return 'danger';
      default: return 'secondary';
    }
  }

  getInventoryHealthPercent(): number {
    if (!this.inventory || this.inventory.total_products === 0) return 0;
    return (this.inventory.healthy_stock_count / this.inventory.total_products) * 100;
  }

  getInventoryHealthColor(): string {
    const percent = this.getInventoryHealthPercent();
    if (percent >= 80) return 'success';
    if (percent >= 50) return 'warning';
    return 'danger';
  }
}