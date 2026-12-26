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
import { forkJoin } from 'rxjs';

import { ApiDashboardService } from '../../services/api-dashboard.service';
import {
  DashboardStats,
  ProfitabilityDashboard,
  InventorySummary,
  UpcomingEvent,
  LowStockResponse,
  EventProfitability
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
  
  // Period selection
  selectedPeriod = 1;
  periodOptions = [
    { label: 'חודש', value: 1 },
    { label: '3 חודשים', value: 3 },
    { label: '6 חודשים', value: 6 },
    { label: 'שנה', value: 12 }
  ];

  // Basic stats
  stats: DashboardStats | null = null;
  
  // Profitability data
  profitability: ProfitabilityDashboard | null = null;
  
  // Inventory
  inventory: InventorySummary | null = null;
  
  today = new Date();

  // Upcoming events
  upcomingEvents: UpcomingEvent[] = [];
  
  // Low stock
  lowStock: LowStockResponse | null = null;

  // Charts
  revenueChartData: any;
  revenueChartOptions: any;
  expenseChartData: any;
  expenseChartOptions: any;
  profitTrendChartData: any;
  profitTrendChartOptions: any;

  // Quick actions
  quickActions = [
    {
      label: 'אירוע חדש',
      icon: 'pi pi-plus',
      route: '/events/new',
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
    
    forkJoin({
      stats: this.dashboardService.getDashboardStats(),
      profitability: this.dashboardService.getProfitabilityDashboard(this.selectedPeriod),
      inventory: this.dashboardService.getInventorySummary(),
      upcoming: this.dashboardService.getUpcomingEvents(30),
      lowStock: this.dashboardService.getLowStockAlerts()
    }).subscribe({
      next: (data) => {
        this.stats = data.stats;
        this.profitability = data.profitability;
        this.inventory = data.inventory;
        this.upcomingEvents = data.upcoming;
        this.lowStock = data.lowStock;
        
        this.updateCharts();
        this.loading = false;
      },
      error: (err) => {
        console.error('Failed to load dashboard data:', err);
        this.loading = false;
      }
    });
  }

  onPeriodChange(): void {
    this.dashboardService.getProfitabilityDashboard(this.selectedPeriod).subscribe({
      next: (data) => {
        this.profitability = data;
        this.updateCharts();
      }
    });
  }

  initializeCharts(): void {
    const font = { family: "'Heebo', 'Segoe UI', sans-serif", size: 12 };
    const money = (value: number) => '₪' + Number(value).toLocaleString('he-IL');
    const muted = token('--muted-foreground', '#78716c');
    const subtle = token('--subtle-foreground', '#a8a29e');
    this.revenueChartOptions = {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: {
          position: 'top',
          align: 'end',
          rtl: true,
          labels: { usePointStyle: true, pointStyle: 'circle', boxWidth: 8, padding: 16, color: muted, font }
        },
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
          grid: { display: false },
          border: { display: false },
          ticks: { color: subtle, font }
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
        {
          type: 'bar',
          label: 'הכנסות',
          data: trends.map(t => t.total_revenue),
          backgroundColor: primary,
          hoverBackgroundColor: token('--primary-dark', '#ea580c'),
          borderRadius: 8,
          maxBarThickness: 28,
          order: 2
        },
        {
          type: 'bar',
          label: 'עלויות',
          data: trends.map(t => t.total_cost),
          backgroundColor: neutral,
          hoverBackgroundColor: token('--muted-foreground', '#78716c'),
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
    return `בעוד ${days} ימים`;
  }

  // Helper methods
  formatCurrency(value: number): string {
    return '₪' + (value || 0).toLocaleString('he-IL', { maximumFractionDigits: 0 });
  }

  formatPercent(value: number): string {
    return (value || 0).toFixed(1) + '%';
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