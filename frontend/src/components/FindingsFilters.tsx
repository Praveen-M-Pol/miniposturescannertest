import type { ChangeEvent } from 'react';

import type { AccountSummary, FindingFilters } from '../api/types';
import { FINDING_STATUSES, PROVIDERS, SEVERITIES } from '../api/types';
import { PROVIDER_LABEL, STATUS_LABEL } from '../utils/format';

interface Props {
  value: FindingFilters;
  accounts: AccountSummary[];
  onChange: (next: FindingFilters) => void;
}

type FilterKey = keyof FindingFilters;

export function FindingsFilters({ value, accounts, onChange }: Props) {
  const set = (key: FilterKey) => (event: ChangeEvent<HTMLSelectElement>) =>
    onChange({ ...value, [key]: event.target.value || undefined });

  const active = Object.values(value).some(Boolean);

  return (
    <div className="filters" role="group" aria-label="Filter findings">
      <label>
        Status
        <select value={value.status ?? ''} onChange={set('status')}>
          <option value="">All</option>
          {FINDING_STATUSES.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </select>
      </label>
      <label>
        Severity
        <select value={value.severity ?? ''} onChange={set('severity')}>
          <option value="">All</option>
          {SEVERITIES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </label>
      <label>
        Provider
        <select value={value.provider ?? ''} onChange={set('provider')}>
          <option value="">All</option>
          {PROVIDERS.map((p) => (
            <option key={p} value={p}>
              {PROVIDER_LABEL[p]}
            </option>
          ))}
        </select>
      </label>
      <label>
        Account
        <select value={value.account_id ?? ''} onChange={set('account_id')}>
          <option value="">All</option>
          {accounts.map((a) => (
            <option key={a.account_id} value={a.account_id}>
              {a.name} ({a.account_id})
            </option>
          ))}
        </select>
      </label>
      <button type="button" className="button button-ghost" disabled={!active} onClick={() => onChange({})}>
        Clear filters
      </button>
    </div>
  );
}
