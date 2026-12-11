import { Component, OnInit, inject } from '@angular/core';
import { MatToolbarModule } from '@angular/material/toolbar';
import { MatTabsModule } from '@angular/material/tabs';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSelectModule } from '@angular/material/select';
import { MatIconModule } from '@angular/material/icon';
import { FormsModule } from '@angular/forms';

import { Api } from './services/api';
import { RunState } from './services/run-state';
import { NavState } from './services/nav-state';
import { Overview } from './components/overview/overview';
import { DataExplorer } from './components/data-explorer/data-explorer';
import { FinalOutput } from './components/final-output/final-output';
import { AuditLineage } from './components/audit-lineage/audit-lineage';
import { LineageMap } from './components/lineage-map/lineage-map';
import { Admin } from './components/admin/admin';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [
    MatToolbarModule,
    MatTabsModule,
    MatFormFieldModule,
    MatSelectModule,
    MatIconModule,
    FormsModule,
    Overview,
    DataExplorer,
    FinalOutput,
    AuditLineage,
    LineageMap,
    Admin,
  ],
  styleUrl: './app.scss',
  templateUrl: './app.html',
})
export class App implements OnInit {
  private api = inject(Api);
  runState = inject(RunState);
  navState = inject(NavState);

  ngOnInit(): void {
    this.api.getRuns().subscribe((runs) => this.runState.setRuns(runs));
  }

  onRunChange(runId: string): void {
    this.runState.select(runId);
  }
}
