import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { jsonResponse, makeFinding, makeScanDetail, renderWithProviders, XSS } from '../test/utils';
import { ScanDetailPage } from './ScanDetailPage';

function mockApi(detail = makeScanDetail()) {
  const fetchMock = vi.fn((url: string) => {
    if (url.includes('/findings')) {
      return Promise.resolve(
        jsonResponse({ items: [makeFinding({ details: XSS })], total: 1, page: 1, page_size: 25 }),
      );
    }
    if (url.endsWith('/api/scans/missing')) {
      return Promise.resolve(jsonResponse({ detail: 'Scan not found' }, 404));
    }
    return Promise.resolve(jsonResponse(detail));
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

const route = { route: '/scans/scan-1', path: '/scans/:scanId' };

describe('ScanDetailPage', () => {
  it('shows the score, counts, per-account scores and findings', async () => {
    mockApi();
    const { container } = renderWithProviders(<ScanDetailPage />, route);

    expect(await screen.findByText('Findings by status')).toBeInTheDocument();
    expect(screen.getByLabelText('Score 60.0')).toBeInTheDocument();
    expect(screen.getByText('63.6')).toBeInTheDocument();
    expect(await screen.findByText(XSS)).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
  });

  it('sends the chosen filter to the API and resets to page 1', async () => {
    const fetchMock = mockApi();
    renderWithProviders(<ScanDetailPage />, { route: '/scans/scan-1?page=2', path: '/scans/:scanId' });
    await screen.findByText('Findings by status');

    await userEvent.selectOptions(screen.getByLabelText('Status'), 'FAIL');

    await waitFor(() => {
      const urls = fetchMock.mock.calls.map(([url]) => url);
      expect(urls).toContain('/api/scans/scan-1/findings?page=1&page_size=25&status=FAIL');
    });
  });

  it('shows "not found" for an unknown scan', async () => {
    mockApi();
    renderWithProviders(<ScanDetailPage />, { route: '/scans/missing', path: '/scans/:scanId' });
    expect(await screen.findByText('Scan not found')).toBeInTheDocument();
  });

  it('shows N/A and a progress note while the scan is running', async () => {
    const fetchMock = mockApi(makeScanDetail({ status: 'RUNNING', finished_at: null, score: null }));
    renderWithProviders(<ScanDetailPage />, route);
    expect(await screen.findByText(/Scan in progress/)).toBeInTheDocument();
    expect(screen.getByText('N/A')).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url]) => url.includes('/findings'))).toBe(false);
  });
});
