/** Score with one decimal, or "N/A" when there were no PASS/FAIL findings. */
export function formatScore(score: number | null | undefined): string {
  return score === null || score === undefined ? 'N/A' : score.toFixed(1);
}

/** A timestamp in the viewer's own time zone, e.g. "18 Nov 2026, 14:03:21 GMT+5:30". */
export function formatDateTime(iso: string, locale?: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat(locale, {
    dateStyle: 'medium',
    timeStyle: 'medium',
  }).format(date);
}

export function durationMs(startIso: string, endIso: string | null, now: number = Date.now()): number {
  const start = new Date(startIso).getTime();
  const end = endIso ? new Date(endIso).getTime() : now;
  return Math.max(0, end - start);
}

/** "850 ms", "3.0 s", "2m 05s". */
export function formatDuration(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)} ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const minutes = Math.floor(seconds / 60);
  const rest = Math.floor(seconds % 60);
  return `${minutes}m ${String(rest).padStart(2, '0')}s`;
}

export function scoreTone(score: number | null | undefined): 'good' | 'warn' | 'bad' | 'none' {
  if (score === null || score === undefined) return 'none';
  if (score >= 80) return 'good';
  if (score >= 50) return 'warn';
  return 'bad';
}

export const STATUS_LABEL: Record<string, string> = {
  PASS: 'Pass',
  FAIL: 'Fail',
  CANNOT_SCAN: 'Cannot scan',
  RUNNING: 'Running',
  COMPLETED: 'Completed',
  FAILED: 'Failed',
};

export const PROVIDER_LABEL: Record<string, string> = {
  aws: 'AWS',
  azure: 'Azure',
  gcp: 'Google Cloud',
};
