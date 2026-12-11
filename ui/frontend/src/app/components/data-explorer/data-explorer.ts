import { Component, OnInit, effect, inject, signal } from '@angular/core';
import { MatListModule } from '@angular/material/list';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatIconModule } from '@angular/material/icon';
import { MatChipsModule } from '@angular/material/chips';
import { MatTooltipModule } from '@angular/material/tooltip';

import { Api, TableMeta, TableData } from '../../services/api';
import { RunState } from '../../services/run-state';
import { NavState } from '../../services/nav-state';

@Component({
  selector: 'app-data-explorer',
  standalone: true,
  imports: [
    MatListModule,
    MatExpansionModule,
    MatPaginatorModule,
    MatProgressSpinnerModule,
    MatIconModule,
    MatChipsModule,
    MatTooltipModule,
  ],
  templateUrl: './data-explorer.html',
  styleUrl: './data-explorer.scss',
})
export class DataExplorer implements OnInit {
  private api = inject(Api);
  runState = inject(RunState);
  private navState = inject(NavState);

  zones = signal<string[]>([]);
  tablesByZone = signal<Record<string, TableMeta[]>>({});
  selected = signal<TableMeta | null>(null);
  data = signal<TableData | null>(null);
  loading = signal(false);
  pageSize = 25;
  pageIndex = 0;

  constructor() {
    effect(() => {
      const key = this.navState.requestedTableKey();
      if (key) {
        const [schema, table] = key.split('.');
        const all = Object.values(this.tablesByZone()).flat();
        const meta = all.find((t) => t.schema === schema && t.table === table);
        if (meta) this.select(meta);
      }
    });

    effect(() => {
      this.runState.selectedRunId();
      if (this.selected()) this.loadData();
    });
  }

  ngOnInit(): void {
    this.api.getCatalog().subscribe((cat) => {
      this.zones.set(cat.zones);
      const grouped: Record<string, TableMeta[]> = {};
      for (const z of cat.zones) grouped[z] = [];
      for (const t of cat.tables) (grouped[t.schema] ??= []).push(t);
      this.tablesByZone.set(grouped);

      const key = this.navState.requestedTableKey();
      if (!key && cat.tables.length > 0) {
        this.select(cat.tables[0]);
      }
    });
  }

  select(meta: TableMeta): void {
    this.selected.set(meta);
    this.pageIndex = 0;
    this.loadData();
  }

  onPage(event: PageEvent): void {
    this.pageIndex = event.pageIndex;
    this.pageSize = event.pageSize;
    this.loadData();
  }

  private loadData(): void {
    const meta = this.selected();
    if (!meta) return;
    this.loading.set(true);
    const runId = meta.run_scoped ? this.runState.selectedRunId() : null;
    // Guard against a stale response: if the user switches table or run
    // again before this request resolves, a late-arriving response for the
    // abandoned (table, run) combination must not overwrite what's now selected.
    // For a non-run-scoped table, the run selector is irrelevant to this
    // request, so a run switch alone must not invalidate it - only a table
    // switch should.
    const isStillCurrent = () =>
      this.selected() === meta && (!meta.run_scoped || this.runState.selectedRunId() === runId);
    this.api
      .getTableData(meta.schema, meta.table, runId, this.pageSize, this.pageIndex * this.pageSize)
      .subscribe({
        next: (d) => {
          if (!isStillCurrent()) return;
          this.data.set(d);
          this.loading.set(false);
        },
        error: () => {
          if (isStillCurrent()) this.loading.set(false);
        },
      });
  }

  cell(row: Record<string, unknown>, col: string): string {
    const v = row[col];
    if (v === null || v === undefined) return '';
    if (typeof v === 'number') {
      return Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: 2 });
    }
    return String(v);
  }
}
