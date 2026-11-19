import { useMemo } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';

import { ApiError } from '../api/client';
import { useFindings, useScan } from '../api/hooks';
import type { FindingFilters, FindingsQuery } from '../api/types';
import { ScoreBadge, StatusBadge } from '../components/Badges';
import { FindingsFilters } from '../components/FindingsFilters';
import { FindingsTable } from '../components/FindingsTable';
import { Pagination } from '../components/Pagination';
import { EmptyState, ErrorState, Loading } from '../components/States';
import { AccountScoresTable, SeverityCountsCard, StatusCountsCard } from '../components/SummaryCards';
import { useNow } from '../hooks/useNow';
import { durationMs, formatDateTime, formatDuration } from '../utils/format';

export const PAGE_SIZE = 25;
const FILTER_KEYS = ['status', 'severity', 'provider', 'account_id'] as const;

/** Filters and page live in the URL so a filtered view can be shared or reloaded. */
function useFindingsQuery(): [FindingsQuery, (filters: FindingFilters) => void, (page: number) => void] {
  const [params, setParams] = useSearchParams();
  const query = useMemo<FindingsQuery>(() => {
    const page = Number.parseInt(params.get('page') ?? '1', 10);
    const result: FindingsQuery = { page: Number.isFinite(page) && page > 0 ? page : 1, page_size: PAGE_SIZE };
    for (const key of FILTER_KEYS) {
      const value = params.get(key);
      if (value) result[key] = value;
    }
    return result;
  }, [params]);

  const setFilters = (filters: FindingFilters) => {
    const next = new URLSearchParams();
    for (const key of FILTER_KEYS) {
      const value = filters[key];
      if (value) next.set(key, value);
    }
    setParams(next, { replace: true }); // changing filters resets to page 1
  };
  const setPage = (page: number) => {
    const next = new URLSearchParams(params);
    next.set('page', String(page));
    setParams(next);
  };
  return [query, setFilters, setPage];
}

export function ScanDetailPage() {
  const { scanId = '' } = useParams();
  const scan = useScan(scanId);
  const [query, setFilters, setPage] = useFindingsQuery();
  const completed = scan.data?.status === 'COMPLETED';
  const findings = useFindings(scanId, query, completed);
  const now = useNow(scan.data?.status === 'RUNNING');

  if (scan.isPending) return <Loading label="Loading scan…" />;
  if (scan.isError) {
    if (scan.error instanceof ApiError && scan.error.status === 404) {
      return (
        <div className="page">
          <EmptyState title="Scan not found">
            <Link to="/">Back to all scans</Link>
          </EmptyState>
        </div>
      );
    }
    return (
      <div className="page">
        <ErrorState error={scan.error} onRetry={() => void scan.refetch()} />
      </div>
    );
  }

  const data = scan.data;
  const filters: FindingFilters = {
    status: query.status,
    severity: query.severity,
    provider: query.provider,
    account_id: query.account_id,
  };

  return (
    <div className="page">
      <p>
        <Link to="/">← All scans</Link>
      </p>
      <header className="page-header">
        <div>
          <h1>
            Scan <span className="mono small">{data.id}</span>
          </h1>
          <p className="muted">
            <StatusBadge status={data.status} /> · started{' '}
            <time dateTime={data.started_at}>{formatDateTime(data.started_at)}</time> · duration{' '}
            {formatDuration(durationMs(data.started_at, data.finished_at, now))}
          </p>
        </div>
        <div className="score-card">
          <span className="muted small">Posture score</span>
          <ScoreBadge score={data.score} large />
        </div>
      </header>

      {data.status === 'RUNNING' ? <Loading label="Scan in progress… results appear when it finishes." /> : null}
      {data.status === 'FAILED' ? (
        <div className="state state-error" role="alert">
          <strong>This scan failed</strong>
          <div>{data.error ?? 'No error message was recorded.'}</div>
        </div>
      ) : null}

      {completed ? (
        <>
          <div className="cards">
            <StatusCountsCard counts={data.counts_by_status} />
            <SeverityCountsCard counts={data.fail_counts_by_severity} />
          </div>
          <AccountScoresTable accounts={data.accounts} />

          <section className="card card-wide" aria-labelledby="findings-heading">
            <h3 id="findings-heading">Findings</h3>
            <FindingsFilters value={filters} accounts={data.accounts} onChange={setFilters} />
            {findings.isPending ? (
              <Loading label="Loading findings…" />
            ) : findings.isError ? (
              <ErrorState error={findings.error} onRetry={() => void findings.refetch()} />
            ) : findings.data.total === 0 ? (
              <EmptyState title="No findings match these filters" />
            ) : (
              <>
                <FindingsTable findings={findings.data.items} />
                <Pagination
                  page={findings.data.page}
                  pageSize={findings.data.page_size}
                  total={findings.data.total}
                  onPageChange={setPage}
                />
              </>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}
