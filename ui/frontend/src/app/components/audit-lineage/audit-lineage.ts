import { Component, effect, inject, signal } from '@angular/core';
import { BaseChartDirective } from 'ng2-charts';
import { ChartConfiguration } from 'chart.js';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';

import { Api, ControlTotalsResponse, LineageTrace } from '../../services/api';
import { RunState } from '../../services/run-state';

const PALETTE = ['#2563eb', '#0891b2', '#047857', '#b45309', '#be123c', '#7c3aed'];

@Component({
  selector: 'app-audit-lineage',
  standalone: true,
  imports: [BaseChartDirective, MatProgressSpinnerModule, MatButtonModule, MatIconModule],
  templateUrl: './audit-lineage.html',
  styleUrl: './audit-lineage.scss',
})
export class AuditLineage {
  private api = inject(Api);
  runState = inject(RunState);

  controlTotals = signal<ControlTotalsResponse | null>(null);
  ingestionChart = signal<ChartConfiguration<'bar'>['data'] | null>(null);
  fallbackChart = signal<ChartConfiguration<'doughnut'>['data'] | null>(null);
  fallbackRows = signal<Record<string, unknown>[]>([]);
  adjustments = signal<Record<string, unknown>[]>([]);
  adjustmentChart = signal<ChartConfiguration<'bar'>['data'] | null>(null);

  candidates = signal<Record<string, unknown>[]>([]);
  selectedCandidateIndex = signal<number | null>(null);
  trace = signal<LineageTrace | null>(null);
  traceLoading = signal(false);

  horizontalBarOptions: ChartConfiguration<'bar'>['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    indexAxis: 'y',
    plugins: { legend: { display: false } },
    scales: { x: { beginAtZero: true } },
  };
  groupedBarOptions: ChartConfiguration<'bar'>['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { position: 'top' } },
    scales: { y: { beginAtZero: true } },
  };
  doughnutOptions: ChartConfiguration<'doughnut'>['options'] = {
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
    // Same "is this still the selected run?" guard as FinalOutput - a run
    // switch fires a fresh load() before the previous run's in-flight
    // requests necessarily resolve, and a stale one landing last would
    // otherwise silently overwrite this panel with the wrong run's data.
    const isStillCurrent = () => this.runState.selectedRunId() === runId;

    this.api.getControlTotals(runId).subscribe((ct) => {
      if (!isStillCurrent()) return;
      this.controlTotals.set(ct);
      this.ingestionChart.set({
        labels: ct.ingestion.map((r) => `${r['ZONE']}.${r['DATASET']}`),
        datasets: [
          { data: ct.ingestion.map((r) => r['ROW_COUNT'] as number), label: 'Row Count', backgroundColor: PALETTE[0] },
        ],
      });
    });

    this.api.getFallbackLevels(runId).subscribe((rows) => {
      if (!isStillCurrent()) return;
      this.fallbackRows.set(rows);
      this.fallbackChart.set({
        labels: rows.map((r) => r['LOADING_FALLBACK_LEVEL'] as string),
        datasets: [{ data: rows.map((r) => r['N_EVENTS'] as number), backgroundColor: PALETTE }],
      });
    });

    this.api.getAdjustments(runId).subscribe((rows) => {
      if (!isStillCurrent()) return;
      this.adjustments.set(rows);
      this.adjustmentChart.set({
        labels: rows.map((r) => String(r['REASON_CODE'])),
        datasets: [
          { data: rows.map((r) => r['TOTAL_ORIGINAL'] as number), label: 'Before Adjustment', backgroundColor: '#94a3b8' },
          { data: rows.map((r) => r['TOTAL_ADJUSTED'] as number), label: 'After Adjustment', backgroundColor: PALETTE[2] },
        ],
      });
    });

    this.api.getLineageCandidates(runId, 15).subscribe((rows) => {
      if (!isStillCurrent()) return;
      this.candidates.set(rows);
      this.selectedCandidateIndex.set(null);
      this.trace.set(null);
      if (rows.length > 0) this.selectCandidate(0);
    });
  }

  selectCandidate(index: number): void {
    const runId = this.runState.selectedRunId();
    const candidate = this.candidates()[index];
    if (!runId || !candidate) return;

    this.selectedCandidateIndex.set(index);
    this.traceLoading.set(true);
    this.api
      .getTrace(
        runId,
        candidate['EVENT_ID'] as number,
        candidate['YEAR_ID'] as number,
        candidate['TREATY_ID'] as number,
      )
      .subscribe({
        next: (t) => {
          if (this.runState.selectedRunId() !== runId) return; // run changed while this trace was in flight
          this.trace.set(t);
          this.traceLoading.set(false);
        },
        error: () => this.traceLoading.set(false),
      });
  }

  fmtCurrency(v: number | null | undefined): string {
    if (v === null || v === undefined) return '-';
    return '$' + Math.round(v).toLocaleString();
  }

  fmtPercent(v: number | null | undefined): string {
    if (v === null || v === undefined) return '-';
    return (v * 100).toFixed(2) + '%';
  }
}
