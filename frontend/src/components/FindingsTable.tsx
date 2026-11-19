import type { Finding } from '../api/types';
import { PROVIDER_LABEL } from '../utils/format';
import { SeverityBadge, StatusBadge } from './Badges';

/**
 * Every string here comes from a customer's cloud snapshot and is untrusted.
 * It is rendered only as React text children (which React escapes), never as HTML.
 */
export function FindingsTable({ findings }: { findings: Finding[] }) {
  return (
    <table className="table findings">
      <thead>
        <tr>
          <th scope="col">Status</th>
          <th scope="col">Severity</th>
          <th scope="col">Check</th>
          <th scope="col">Provider</th>
          <th scope="col">Account</th>
          <th scope="col">Region</th>
          <th scope="col">Resource</th>
          <th scope="col">Details</th>
        </tr>
      </thead>
      <tbody>
        {findings.map((f) => (
          <tr key={f.id}>
            <td>
              <StatusBadge status={f.status} />
            </td>
            <td>
              <SeverityBadge severity={f.severity} />
            </td>
            <td>
              <div className="mono">{f.check_id}</div>
              <div className="muted small">{f.title}</div>
            </td>
            <td>{PROVIDER_LABEL[f.provider] ?? f.provider}</td>
            <td className="mono small">{f.account_id}</td>
            <td className="small">{f.region ?? '—'}</td>
            <td className="mono small">{f.resource_id ?? <span className="muted">(account-level)</span>}</td>
            <td className="details">{f.details}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
