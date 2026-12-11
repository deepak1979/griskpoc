import { Injectable, signal } from '@angular/core';
import { RunInfo } from './api';

@Injectable({ providedIn: 'root' })
export class RunState {
  readonly runs = signal<RunInfo[]>([]);
  readonly selectedRunId = signal<string | null>(null);

  setRuns(runs: RunInfo[]): void {
    this.runs.set(runs);
    if (!this.selectedRunId() && runs.length > 0) {
      this.selectedRunId.set(runs[0].RUN_ID);
    }
  }

  select(runId: string): void {
    this.selectedRunId.set(runId);
  }
}
