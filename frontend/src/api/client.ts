import type { FindingsPage, FindingsQuery, ScanDetail, ScanSummary } from './types';

// Same-origin by default: nginx (prod) or the Vite dev proxy forwards /api.
const BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? '';

export class ApiError extends Error {
  /** HTTP status, or null when the API could not be reached at all. */
  readonly status: number | null;

  constructor(message: string, status: number | null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }

  get unreachable(): boolean {
    return this.status === null || this.status === 502 || this.status === 503 || this.status === 504;
  }
}

export const UNREACHABLE_MESSAGE = "Can't reach the Mini Gauntlet API. Is the backend running?";

// Fallbacks when the response has no JSON `detail` (e.g. nginx's own 429 page).
const FRIENDLY_MESSAGES: Record<number, string> = {
  401: 'The API refused to start the scan (missing or invalid API key).',
  413: 'The request was too large.',
  429: 'Too many scans right now. Wait a few seconds and try again.',
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      },
    });
  } catch {
    throw new ApiError(UNREACHABLE_MESSAGE, null);
  }

  if (!response.ok) {
    if ([502, 503, 504].includes(response.status)) {
      throw new ApiError(UNREACHABLE_MESSAGE, response.status);
    }
    let message = FRIENDLY_MESSAGES[response.status] ?? `Request failed (HTTP ${response.status})`;
    try {
      const body: unknown = await response.json();
      const detail = (body as { detail?: unknown } | null)?.detail;
      if (typeof detail === 'string') message = detail;
    } catch {
      // Non-JSON error body: keep the generic message.
    }
    throw new ApiError(message, response.status);
  }
  return (await response.json()) as T;
}

function toQueryString(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : '';
}

export const api = {
  listScans: () => request<ScanSummary[]>('/api/scans'),

  getScan: (id: string) => request<ScanDetail>(`/api/scans/${encodeURIComponent(id)}`),

  getFindings: (id: string, query: FindingsQuery) =>
    request<FindingsPage>(
      `/api/scans/${encodeURIComponent(id)}/findings${toQueryString({ ...query })}`,
    ),

  createScan: (accountIds?: string[]) =>
    request<ScanSummary>('/api/scans', {
      method: 'POST',
      body: JSON.stringify(accountIds ? { account_ids: accountIds } : {}),
    }),
};
