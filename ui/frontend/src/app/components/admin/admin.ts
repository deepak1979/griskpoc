import { Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { SlicePipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { Subscription, interval } from 'rxjs';

import { Api, JobStatus } from '../../services/api';
import { RunState } from '../../services/run-state';
import { NavState } from '../../services/nav-state';

const MIN_LOCATIONS = 10;
const MAX_LOCATIONS = 5000;
const POLL_INTERVAL_MS = 2000;

@Component({
  selector: 'app-admin',
  standalone: true,
  imports: [FormsModule, SlicePipe, MatButtonModule, MatFormFieldModule, MatInputModule, MatIconModule, MatProgressBarModule],
  templateUrl: './admin.html',
  styleUrl: './admin.scss',
})
export class Admin implements OnInit, OnDestroy {
  private api = inject(Api);
  private runState = inject(RunState);
  private navState = inject(NavState);

  readonly minLocations = MIN_LOCATIONS;
  readonly maxLocations = MAX_LOCATIONS;

  numLocations = 400;
  seed: number | null = null;

  submitting = signal(false);
  currentJob = signal<JobStatus | null>(null);
  history = signal<JobStatus[]>([]);
  validationError = signal<string | null>(null);

  private pollSub: Subscription | null = null;

  ngOnInit(): void {
    this.loadHistory();
  }

  ngOnDestroy(): void {
    this.pollSub?.unsubscribe();
  }

  private loadHistory(): void {
    this.api.getJobs().subscribe((jobs) => this.history.set(jobs));
  }

  startRun(): void {
    this.validationError.set(null);

    if (!Number.isInteger(this.numLocations) || this.numLocations < MIN_LOCATIONS || this.numLocations > MAX_LOCATIONS) {
      this.validationError.set(`Number of exposure locations must be an integer between ${MIN_LOCATIONS} and ${MAX_LOCATIONS}.`);
      return;
    }

    this.submitting.set(true);
    this.currentJob.set(null);
    this.api.createRun(this.numLocations, this.seed).subscribe({
      next: (res) => {
        this.submitting.set(false);
        this.pollJob(res.job_id);
      },
      error: (err) => {
        this.submitting.set(false);
        this.validationError.set(err?.error?.detail ?? 'Failed to start the run - is the backend running?');
      },
    });
  }

  private pollJob(jobId: string): void {
    this.pollSub?.unsubscribe();
    this.pollSub = interval(POLL_INTERVAL_MS).subscribe(() => {
      this.api.getJobStatus(jobId).subscribe((job) => {
        this.currentJob.set(job);
        if (job.status !== 'running') {
          this.pollSub?.unsubscribe();
          this.loadHistory();
        }
      });
    });
    // fetch immediately too, don't wait for the first interval tick
    this.api.getJobStatus(jobId).subscribe((job) => this.currentJob.set(job));
  }

  viewRun(runId: string): void {
    // Select the run - and only THEN switch tabs. Flipping the tab first
    // (before this HTTP call resolves) would construct/activate Final
    // Output while the old run_id is still selected, firing an avoidable
    // load for the wrong run before the correct selection lands.
    this.api.getRuns().subscribe((runs) => {
      this.runState.setRuns(runs);
      this.runState.select(runId);
      this.navState.selectedTabIndex.set(2); // jump to "3. Final Output"
    });
  }

  summaryEntries(summary: Record<string, unknown> | null): [string, unknown][] {
    if (!summary) return [];
    return Object.entries(summary).filter(([key]) => key !== 'run_id');
  }
}
