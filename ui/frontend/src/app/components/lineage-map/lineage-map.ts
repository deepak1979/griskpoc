import { Component, effect, inject, signal } from '@angular/core';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatTooltipModule } from '@angular/material/tooltip';

import { Api, LineageDomain } from '../../services/api';
import { RunState } from '../../services/run-state';
import { NavState } from '../../services/nav-state';

@Component({
  selector: 'app-lineage-map',
  standalone: true,
  imports: [MatProgressSpinnerModule, MatTooltipModule],
  templateUrl: './lineage-map.html',
  styleUrl: './lineage-map.scss',
})
export class LineageMap {
  private api = inject(Api);
  runState = inject(RunState);
  private navState = inject(NavState);

  loading = signal(false);
  domains = signal<LineageDomain[]>([]);

  constructor() {
    effect(() => {
      const runId = this.runState.selectedRunId();
      if (runId) this.load(runId);
    });
  }

  private load(runId: string): void {
    this.loading.set(true);
    // Same "is this still the selected run?" guard used across the other
    // tabs - a run switch fires a fresh load() before the previous one's
    // request necessarily resolves.
    const isStillCurrent = () => this.runState.selectedRunId() === runId;

    this.api.getLineageDomains(runId).subscribe({
      next: (d) => {
        if (!isStillCurrent()) return;
        this.domains.set(d);
        this.loading.set(false);
      },
      error: () => {
        if (isStillCurrent()) this.loading.set(false);
      },
    });
  }

  openTable(schema: string, table: string): void {
    this.navState.openTableInExplorer(`${schema}.${table}`);
  }

  fmtCount(n: number): string {
    return n.toLocaleString();
  }
}
