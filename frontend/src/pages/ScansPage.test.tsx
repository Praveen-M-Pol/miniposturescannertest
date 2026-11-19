import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { jsonResponse, makeScan, renderWithProviders } from '../test/utils';
import { ScansPage } from './ScansPage';

describe('ScansPage', () => {
  it('shows a clear error when the API is down', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    renderWithProviders(<ScansPage />);
    expect(await screen.findByRole('alert')).toHaveTextContent('API unavailable');
    expect(screen.getByRole('alert')).toHaveTextContent("Can't reach the Mini Gauntlet API");
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
  });

  it('shows the empty state when there are no scans', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse([])));
    renderWithProviders(<ScansPage />);
    expect(await screen.findByText('No scans yet')).toBeInTheDocument();
  });

  it('lists scans with score, duration and N/A for scans without a score', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse([
          makeScan(),
          makeScan({
            id: 'scan-2',
            status: 'FAILED',
            finished_at: '2026-11-18T10:00:00.500Z',
            score: null,
            error: 'Snapshot could not be read',
          }),
        ]),
      ),
    );
    renderWithProviders(<ScansPage />);
    expect(await screen.findByText('60.0')).toBeInTheDocument();
    expect(screen.getByText('3.0 s')).toBeInTheDocument();
    expect(screen.getByText('N/A')).toBeInTheDocument();
    expect(screen.getByText('Failed')).toBeInTheDocument();
  });

  it('explains a rate-limited scan start', async () => {
    const fetchMock = vi.fn((_url: string, init?: RequestInit) =>
      Promise.resolve(
        init?.method === 'POST'
          ? new Response('<html>429 Too Many Requests</html>', { status: 429 })
          : jsonResponse([]),
      ),
    );
    vi.stubGlobal('fetch', fetchMock);
    renderWithProviders(<ScansPage />);
    await screen.findByText('No scans yet');
    await userEvent.click(screen.getByRole('button', { name: 'Run scan' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Too many scans right now');
  });

  it('starts a scan and shows it as running', async () => {
    const running = makeScan({ id: 'new', status: 'RUNNING', finished_at: null, score: null,
      counts_by_status: { PASS: 0, FAIL: 0, CANNOT_SCAN: 0 } });
    // Behaves like the API: once a scan is started, the list includes it.
    let scans: unknown[] = [];
    const fetchMock = vi.fn((_url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        scans = [running];
        return Promise.resolve(jsonResponse(running, 202));
      }
      return Promise.resolve(jsonResponse(scans));
    });
    vi.stubGlobal('fetch', fetchMock);
    renderWithProviders(<ScansPage />);

    await screen.findByText('No scans yet');
    await userEvent.click(screen.getByRole('button', { name: 'Run scan' }));

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith('/api/scans', expect.objectContaining({ method: 'POST' })),
    );
    expect(await screen.findByText('Running')).toBeInTheDocument();
  });
});
