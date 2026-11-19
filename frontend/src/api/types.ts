// Mirrors backend/app/schemas.py.

export type ScanStatus = 'RUNNING' | 'COMPLETED' | 'FAILED';
export type FindingStatus = 'PASS' | 'FAIL' | 'CANNOT_SCAN';
export type Severity = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';
export type Provider = 'aws' | 'azure' | 'gcp';

export const FINDING_STATUSES: FindingStatus[] = ['FAIL', 'CANNOT_SCAN', 'PASS'];
export const SEVERITIES: Severity[] = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'];
export const PROVIDERS: Provider[] = ['aws', 'azure', 'gcp'];

export type StatusCounts = Record<FindingStatus, number>;
export type SeverityCounts = Record<Severity, number>;

export interface ScanSummary {
  id: string;
  status: ScanStatus;
  started_at: string;
  finished_at: string | null;
  account_ids: string[];
  score: number | null;
  counts_by_status: StatusCounts;
  error: string | null;
}

export interface AccountSummary {
  account_id: string;
  name: string;
  provider: string;
  score: number | null;
  counts_by_status: StatusCounts;
  fail_counts_by_severity: SeverityCounts;
}

export interface ScanDetail extends ScanSummary {
  fail_counts_by_severity: SeverityCounts;
  accounts: AccountSummary[];
}

export interface Finding {
  id: number;
  scan_id: string;
  check_id: string;
  title: string;
  provider: string;
  account_id: string;
  region: string | null;
  resource_id: string | null;
  status: FindingStatus;
  severity: Severity;
  details: string;
}

export interface FindingsPage {
  items: Finding[];
  total: number;
  page: number;
  page_size: number;
}

export interface FindingFilters {
  status?: string;
  severity?: string;
  provider?: string;
  account_id?: string;
}

export interface FindingsQuery extends FindingFilters {
  page: number;
  page_size: number;
}
