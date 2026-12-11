import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';

export interface RunInfo {
  RUN_ID: string;
  SEED: number;
  INPUT_HASH: string;
  CREATED_AT: string;
}

export interface TableMeta {
  schema: string;
  table: string;
  run_scoped: boolean;
  label: string;
  description: string;
}

export interface TableCatalog {
  zones: string[];
  tables: TableMeta[];
}

export interface ProcessStep {
  id: string;
  title: string;
  business: string;
  technical: string;
  snowflake: string;
  tables: string[];
}

export interface TableData {
  schema: string;
  table: string;
  label: string;
  description: string;
  run_scoped: boolean;
  total: number;
  limit: number;
  offset: number;
  columns: string[];
  rows: Record<string, unknown>[];
}

export interface OutputSummary {
  run_id: string;
  total_tiv: number;
  total_gross_loss: number;
  total_recoveries: number;
  num_events: number;
  num_treaties: number;
  num_locations: number;
}

export interface ControlTotalsResponse {
  ingestion: Record<string, unknown>[];
  production_summary: { n_writes: number; total_rows: number; total_recovery: number };
}

export interface CreateRunResponse {
  job_id: string;
  run_id: string;
}

export interface JobStatus {
  job_id: string;
  run_id: string;
  num_locations: number;
  seed: number | null;
  status: 'running' | 'done' | 'error';
  logs: string[];
  summary: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
}

export interface LineageDomainTable {
  schema: string;
  table: string;
  label: string;
  run_scoped: boolean;
  row_count: number;
}

export interface LineageDomain {
  id: string;
  title: string;
  tables: LineageDomainTable[];
}

export interface LineageTrace {
  run: { seed: number; input_hash: string; created_at: string };
  exposure: {
    peril: string; peril_name: string; region: string; region_name: string;
    mean_loss: number; annual_rate: number; event_name: string; severity_band: string;
  } | null;
  loading_factor: { factor: number; level: string } | null;
  simulated_loss: number | null;
  event_seq: number | null;
  adjustment: {
    original: number; adjusted: number; multiplier: number; reason_code: string; approver: string;
  } | null;
  treaty: { treaty_name: string; cedant_name: string; type: string; recovery: number } | null;
}

const BASE = 'http://localhost:8010/api';

@Injectable({ providedIn: 'root' })
export class Api {
  constructor(private http: HttpClient) {}

  getRuns(): Observable<RunInfo[]> {
    return this.http.get<RunInfo[]>(`${BASE}/runs`);
  }

  getCatalog(): Observable<TableCatalog> {
    return this.http.get<TableCatalog>(`${BASE}/catalog`);
  }

  getProcess(): Observable<ProcessStep[]> {
    return this.http.get<ProcessStep[]>(`${BASE}/process`);
  }

  getReference(kind: 'perils' | 'regions' | 'business-units' | 'treaties'): Observable<Record<string, unknown>[]> {
    return this.http.get<Record<string, unknown>[]>(`${BASE}/reference/${kind}`);
  }

  getTableData(
    schema: string,
    table: string,
    runId: string | null,
    limit: number,
    offset: number,
  ): Observable<TableData> {
    let params = new HttpParams().set('limit', limit).set('offset', offset);
    if (runId) params = params.set('run_id', runId);
    return this.http.get<TableData>(`${BASE}/tables/${schema}/${table}`, { params });
  }

  getOutputSummary(runId: string): Observable<OutputSummary> {
    return this.http.get<OutputSummary>(`${BASE}/output/summary`, { params: { run_id: runId } });
  }

  getGrossByYear(runId: string): Observable<Record<string, unknown>[]> {
    return this.http.get<Record<string, unknown>[]>(`${BASE}/output/gross-by-year`, { params: { run_id: runId } });
  }

  getRecoveriesByType(runId: string): Observable<Record<string, unknown>[]> {
    return this.http.get<Record<string, unknown>[]>(`${BASE}/output/recoveries-by-type`, {
      params: { run_id: runId },
    });
  }

  getTopTreaties(runId: string, limit = 10): Observable<Record<string, unknown>[]> {
    return this.http.get<Record<string, unknown>[]>(`${BASE}/output/top-treaties`, {
      params: { run_id: runId, limit },
    });
  }

  getGrossByPeril(runId: string): Observable<Record<string, unknown>[]> {
    return this.http.get<Record<string, unknown>[]>(`${BASE}/output/gross-by-peril`, {
      params: { run_id: runId },
    });
  }

  getGrossByBu(runId: string): Observable<Record<string, unknown>[]> {
    return this.http.get<Record<string, unknown>[]>(`${BASE}/output/gross-by-bu`, {
      params: { run_id: runId },
    });
  }

  getControlTotals(runId: string): Observable<ControlTotalsResponse> {
    return this.http.get<ControlTotalsResponse>(`${BASE}/audit/control-totals`, { params: { run_id: runId } });
  }

  getFallbackLevels(runId: string): Observable<Record<string, unknown>[]> {
    return this.http.get<Record<string, unknown>[]>(`${BASE}/audit/fallback-levels`, { params: { run_id: runId } });
  }

  getAdjustments(runId: string): Observable<Record<string, unknown>[]> {
    return this.http.get<Record<string, unknown>[]>(`${BASE}/audit/adjustments`, { params: { run_id: runId } });
  }

  getLineageCandidates(runId: string, limit = 15): Observable<Record<string, unknown>[]> {
    return this.http.get<Record<string, unknown>[]>(`${BASE}/audit/lineage-candidates`, {
      params: { run_id: runId, limit },
    });
  }

  getTrace(runId: string, eventId: number, yearId: number, treatyId: number): Observable<LineageTrace> {
    return this.http.get<LineageTrace>(`${BASE}/audit/trace`, {
      params: { run_id: runId, event_id: eventId, year_id: yearId, treaty_id: treatyId },
    });
  }

  getLineageDomains(runId: string): Observable<LineageDomain[]> {
    return this.http.get<LineageDomain[]>(`${BASE}/lineage/domains`, { params: { run_id: runId } });
  }

  createRun(numLocations: number, seed: number | null): Observable<CreateRunResponse> {
    return this.http.post<CreateRunResponse>(`${BASE}/admin/create-run`, { num_locations: numLocations, seed });
  }

  getJobStatus(jobId: string): Observable<JobStatus> {
    return this.http.get<JobStatus>(`${BASE}/admin/jobs/${jobId}`);
  }

  getJobs(): Observable<JobStatus[]> {
    return this.http.get<JobStatus[]>(`${BASE}/admin/jobs`);
  }
}
