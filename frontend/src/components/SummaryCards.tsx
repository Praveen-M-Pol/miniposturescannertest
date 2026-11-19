import type { AccountSummary, SeverityCounts, StatusCounts } from '../api/types';
import { FINDING_STATUSES, SEVERITIES } from '../api/types';
import { PROVIDER_LABEL, STATUS_LABEL } from '../utils/format';
import { ScoreBadge } from './Badges';

export function StatusCountsCard({ counts }: { counts: StatusCounts }) {
  return (
    <section className="card" aria-labelledby="status-counts">
      <h3 id="status-counts">Findings by status</h3>
      <dl className="counts">
        {FINDING_STATUSES.map((status) => (
          <div key={status} className={`count status-${status.toLowerCase()}`}>
            <dt>{STATUS_LABEL[status]}</dt>
            <dd>{counts[status] ?? 0}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function SeverityCountsCard({ counts }: { counts: SeverityCounts }) {
  return (
    <section className="card" aria-labelledby="severity-counts">
      <h3 id="severity-counts">Failures by severity</h3>
      <dl className="counts">
        {SEVERITIES.map((severity) => (
          <div key={severity} className={`count severity-${severity.toLowerCase()}`}>
            <dt>{severity}</dt>
            <dd>{counts[severity] ?? 0}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function AccountScoresTable({ accounts }: { accounts: AccountSummary[] }) {
  return (
    <section className="card card-wide" aria-labelledby="account-scores">
      <h3 id="account-scores">Score per account</h3>
      {accounts.length === 0 ? (
        <p className="muted">No accounts in this scan.</p>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Account</th>
              <th scope="col">Provider</th>
              <th scope="col">Account ID</th>
              <th scope="col" className="num">Pass</th>
              <th scope="col" className="num">Fail</th>
              <th scope="col" className="num">Cannot scan</th>
              <th scope="col" className="num">Score</th>
            </tr>
          </thead>
          <tbody>
            {accounts.map((a) => (
              <tr key={a.account_id}>
                <td>{a.name}</td>
                <td>{PROVIDER_LABEL[a.provider] ?? a.provider}</td>
                <td className="mono">{a.account_id}</td>
                <td className="num">{a.counts_by_status.PASS}</td>
                <td className="num">{a.counts_by_status.FAIL}</td>
                <td className="num">{a.counts_by_status.CANNOT_SCAN}</td>
                <td className="num">
                  <ScoreBadge score={a.score} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
