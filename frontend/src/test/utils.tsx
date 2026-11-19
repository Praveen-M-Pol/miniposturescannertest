import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import type { ReactElement } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';

import type { Finding, ScanDetail, ScanSummary } from '../api/types';

export function renderWithProviders(ui: ReactElement, { route = '/', path = '/' } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route path={path} element={ui} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

export const XSS = "<img src=x onerror=alert('untrusted-input')> temporary rule";

export function makeFinding(overrides: Partial<Finding> = {}): Finding {
  return {
    id: 1,
    scan_id: 'scan-1',
    check_id: 'GCP-VPC-01',
    title: "Firewall rule doesn't expose SSH or RDP to the internet",
    provider: 'gcp',
    account_id: 'example-corp-gcp',
    region: 'global',
    resource_id: 'allow-rdp-anywhere',
    status: 'FAIL',
    severity: 'CRITICAL',
    details: "Rule 'allow-rdp-anywhere' allows tcp on port 3389 from 0.0.0.0/0 (exposes RDP/3389)",
    ...overrides,
  };
}

export function makeScan(overrides: Partial<ScanSummary> = {}): ScanSummary {
  return {
    id: 'scan-1',
    status: 'COMPLETED',
    started_at: '2026-11-18T10:00:00Z',
    finished_at: '2026-11-18T10:00:03Z',
    account_ids: ['123456789012', '210987654321', '8f14e45f-ceea-4e7a-9d3b-2f6c1a0b7d21', 'example-corp-gcp'],
    score: 60,
    counts_by_status: { PASS: 27, FAIL: 18, CANNOT_SCAN: 4 },
    error: null,
    ...overrides,
  };
}

export function makeScanDetail(overrides: Partial<ScanDetail> = {}): ScanDetail {
  return {
    ...makeScan(),
    fail_counts_by_severity: { CRITICAL: 7, HIGH: 8, MEDIUM: 2, LOW: 1 },
    accounts: [
      {
        account_id: 'example-corp-gcp',
        name: 'example-corp-gcp',
        provider: 'gcp',
        score: 63.6,
        counts_by_status: { PASS: 7, FAIL: 4, CANNOT_SCAN: 0 },
        fail_counts_by_severity: { CRITICAL: 1, HIGH: 2, MEDIUM: 0, LOW: 1 },
      },
    ],
    ...overrides,
  };
}
