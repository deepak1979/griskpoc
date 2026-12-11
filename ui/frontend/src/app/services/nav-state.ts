import { Injectable, signal } from '@angular/core';

@Injectable({ providedIn: 'root' })
export class NavState {
  readonly selectedTabIndex = signal(0);
  readonly requestedTableKey = signal<string | null>(null);

  openTableInExplorer(schemaDotTable: string): void {
    this.requestedTableKey.set(schemaDotTable);
    this.selectedTabIndex.set(1);
  }
}
