import { Link } from 'react-router-dom';

import { useScans, useStartScan } from '../api/hooks';
import { StatusBadge, ScoreBadge } from '../components/Badges';
import { EmptyState, ErrorState, Loading } from '../components/States';
import { useNow } from '../hooks/useNow';
import { durationMs, formatDateTime, formatDuration } from '../utils/format';

export function ScansPage() {
  const scans = useScans();
  const startScan = useStartScan();
  const anyRunning = scans.data?.some((s) => s.status === 'RUNNING') ?? false;
  const now = useNow(anyRunning);

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Scans</h1>
          <p className="muted">Every posture scan of the inventory snapshot, newest first.</p>
        </div>
        <button
          type="button"
          className="button button-primary"
          onClick={() => startScan.mutate(undefined)}
          disabled={startScan.isPending}
        >
          {startScan.isPending ? 'Starting…' : 'Run scan'}
        </button>
      </header>

      {startScan.isError ? <ErrorState error={startScan.error} /> : null}

      {scans.isPending ? (
        <Loading label="Loading scans…" />
      ) : scans.isError ? (
        <ErrorState error={scans.error} onRetry={() => void scans.refetch()} />
      ) : scans.data.length === 0 ? (
        <EmptyState title="No scans yet">Click “Run scan” to scan every account in the snapshot.</EmptyState>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Status</th>
              <th scope="col">Started</th>
              <th scope="col">Duration</th>
              <th scope="col">Accounts</th>
              <th scope="col" className="num">Pass</th>
              <th scope="col" className="num">Fail</th>
              <th scope="col" className="num">Cannot scan</th>
              <th scope="col" className="num">Score</th>
              <th scope="col">
                <span className="visually-hidden">Open</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {scans.data.map((scan) => (
              <tr key={scan.id}>
                <td>
                  <StatusBadge status={scan.status} />
                </td>
                <td>
                  <time dateTime={scan.started_at}>{formatDateTime(scan.started_at)}</time>
                </td>
                <td>{formatDuration(durationMs(scan.started_at, scan.finished_at, now))}</td>
                <td>{scan.account_ids.length}</td>
                <td className="num">{scan.counts_by_status.PASS}</td>
                <td className="num">{scan.counts_by_status.FAIL}</td>
                <td className="num">{scan.counts_by_status.CANNOT_SCAN}</td>
                <td className="num">
                  <ScoreBadge score={scan.score} />
                </td>
                <td>
                  <Link to={`/scans/${encodeURIComponent(scan.id)}`}>View</Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
