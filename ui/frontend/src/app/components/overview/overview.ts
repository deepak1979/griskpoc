import { Component, OnInit, inject, signal } from '@angular/core';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatCardModule } from '@angular/material/card';

import { Api, ProcessStep } from '../../services/api';
import { NavState } from '../../services/nav-state';

@Component({
  selector: 'app-overview',
  standalone: true,
  imports: [MatExpansionModule, MatButtonModule, MatIconModule, MatCardModule],
  templateUrl: './overview.html',
  styleUrl: './overview.scss',
})
export class Overview implements OnInit {
  private api = inject(Api);
  private navState = inject(NavState);

  steps = signal<ProcessStep[]>([]);

  ngOnInit(): void {
    this.api.getProcess().subscribe((steps) => this.steps.set(steps));
  }

  openTable(key: string): void {
    this.navState.openTableInExplorer(key);
  }
}
