import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api } from './client';
import type { FindingsQuery, ScanSummary } from './types';

/** How often a RUNNING scan is re-fetched (the brief allows 1-2 s). */
export const POLL_MS = 1500;

export const queryKeys = {
  scans: ['scans'] as const,
  scan: (id: string) => ['scans', id] as const,
  findings: (id: string, query: FindingsQuery) => ['scans', id, 'findings', query] as const,
};

export function useScans() {
  return useQuery({
    queryKey: queryKeys.scans,
    queryFn: api.listScans,
    refetchInterval: (query) =>
      query.state.data?.some((scan) => scan.status === 'RUNNING') ? POLL_MS : false,
  });
}

export function useScan(id: string) {
  return useQuery({
    queryKey: queryKeys.scan(id),
    queryFn: () => api.getScan(id),
    refetchInterval: (query) => (query.state.data?.status === 'RUNNING' ? POLL_MS : false),
  });
}

/** Findings are written when a scan finishes, so only fetch them once it has. */
export function useFindings(id: string, query: FindingsQuery, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.findings(id, query),
    queryFn: () => api.getFindings(id, query),
    enabled,
    placeholderData: keepPreviousData,
  });
}

export function useStartScan() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (accountIds?: string[]) => api.createScan(accountIds),
    onSuccess: (scan) => {
      // Show the new RUNNING scan immediately; polling takes over from there.
      client.setQueryData(queryKeys.scans, (old: ScanSummary[] | undefined) => [
        scan,
        ...(old ?? []).filter((s) => s.id !== scan.id),
      ]);
      void client.invalidateQueries({ queryKey: queryKeys.scans, exact: true });
    },
  });
}
