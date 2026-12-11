import { Component, effect, inject, signal } from '@angular/core';
import { BaseChartDirective } from 'ng2-charts';
import { ChartConfiguration } from 'chart.js';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';

import { Api, OutputSummary } from '../../services/api';
import { RunState } from '../../services/run-state';

const PALETTE = ['#2563eb', '#0891b2', '#047857', '#b45309', '#be123c', '#7c3aed', '#0d9488', '#be185d'];

@Component({
  selector: 'app-final-output',
  standalone: true,
  imports: [BaseChartDirective, MatProgressSpinnerModule],
  templateUrl: './final-output.html',
  styleUrl: './final-output.scss',
})
export class FinalOutput {
  private api = inject(Api);
  runState = inject(RunState);

  loading = signal(false);
  summary = signal<OutputSummary | null>(null);
  topTreaties = signal<Record<string, unknown>[]>([]);

  grossByYearChart = signal<ChartConfiguration<'bar'>['data'] | null>(null);
  recoveriesByTypeChart = signal<ChartConfiguration<'doughnut'>['data'] | null>(null);
  grossByPerilChart = signal<ChartConfiguration<'bar'>['data'] | null>(null);
  grossByBuChart = signal<ChartConfiguration<'pie'>['data'] | null>(null);

  barOptions: ChartConfiguration<'bar'>['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false } },
    scales: { y: { beginAtZero: true } },
  };
  horizontalBarOptions: ChartConfiguration<'bar'>['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    indexAxis: 'y',
    plugins: { legend: { display: false } },
    scales: { x: { beginAtZero: true } },
  };
  pieOptions: ChartConfiguration<'pie' | 'doughnut'>['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { position: 'right' } },
  };

  constructor() {
    effect(() => {
      const runId = this.runState.selectedRunId();
      if (runId) this.load(runId);
    });
  }

  private load(runId: string): void {
    this.loading.set(true);

    // Guard every response with "is this still the selected run?" - switching
    // runs quickly fires a fresh load() before the previous one's HTTP
    // requests have all resolved, and network/Snowflake timing gives no
    // guarantee the earlier request's response arrives first. Without this
    // guard, a stale response for a since-abandoned run can land last and
    // silently overwrite the correct data for the run actually selected.
    const isStillCurrent = () => this.runState.selectedRunId() === runId;

    this.api.getOutputSummary(runId).subscribe((s) => {
      if (isStillCurrent()) this.summary.set(s);
    });

    this.api.getGrossByYear(runId).subscribe((rows) => {
      if (!isStillCurrent()) return;
      this.grossByYearChart.set({
        labels: rows.map((r) => `Year ${r['YEAR_ID']}`),
        datasets: [{ data: rows.map((r) => r['GROSS_LOSS'] as number), label: 'Gross Loss', backgroundColor: PALETTE[0] }],
      });
    });

    this.api.getRecoveriesByType(runId).subscribe((rows) => {
      if (!isStillCurrent()) return;
      this.recoveriesByTypeChart.set({
        labels: rows.map((r) => `${r['TYPE']} (${r['N_TREATIES']} treaties)`),
        datasets: [{ data: rows.map((r) => r['TOTAL_RECOVERY'] as number), backgroundColor: PALETTE }],
      });
    });

    this.api.getGrossByPeril(runId).subscribe((rows) => {
      if (!isStillCurrent()) return;
      this.grossByPerilChart.set({
        labels: rows.map((r) => r['PERIL_NAME'] as string),
        datasets: [{ data: rows.map((r) => r['GROSS_LOSS'] as number), label: 'Gross Loss', backgroundColor: PALETTE[1] }],
      });
    });

    this.api.getGrossByBu(runId).subscribe((rows) => {
      if (!isStillCurrent()) return;
      this.grossByBuChart.set({
        labels: rows.map((r) => r['BU_NAME'] as string),
        datasets: [{ data: rows.map((r) => r['GROSS_LOSS'] as number), backgroundColor: PALETTE }],
      });
    });

    this.api.getTopTreaties(runId, 10).subscribe((rows) => {
      if (!isStillCurrent()) return;
      this.topTreaties.set(rows);
      this.loading.set(false);
    });
  }

  fmtCurrency(v: number | undefined): string {
    if (v === undefined || v === null) return '-';
    return '$' + Math.round(v).toLocaleString();
  }

  fmtNumber(v: number | undefined): string {
    if (v === undefined || v === null) return '-';
    return Math.round(v).toLocaleString();
  }
}
