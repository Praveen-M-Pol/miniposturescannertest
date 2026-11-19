import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { makeFinding, XSS } from '../test/utils';
import { FindingsTable } from './FindingsTable';

describe('FindingsTable', () => {
  it('renders one row per finding with its status, severity and details', () => {
    render(
      <FindingsTable
        findings={[
          makeFinding(),
          makeFinding({
            id: 2,
            check_id: 'AWS-IAM-01',
            status: 'CANNOT_SCAN',
            severity: 'HIGH',
            resource_id: null,
            details: 'Could not read iam_users: AccessDenied',
          }),
        ]}
      />,
    );
    const rows = screen.getAllByRole('row').slice(1); // skip the header row
    expect(rows).toHaveLength(2);
    expect(within(rows[0]!).getByText('Fail')).toBeInTheDocument();
    expect(within(rows[0]!).getByText('CRITICAL')).toBeInTheDocument();
    expect(within(rows[1]!).getByText('Cannot scan')).toBeInTheDocument();
    expect(within(rows[1]!).getByText('(account-level)')).toBeInTheDocument();
    expect(within(rows[1]!).getByText(/AccessDenied/)).toBeInTheDocument();
  });

  it('renders untrusted snapshot strings as text, never as HTML', () => {
    const { container } = render(
      <FindingsTable findings={[makeFinding({ details: XSS, resource_id: '<b>bold</b>' })]} />,
    );
    // The payload is visible literally...
    expect(screen.getByText(XSS)).toBeInTheDocument();
    expect(screen.getByText('<b>bold</b>')).toBeInTheDocument();
    // ...and no element was created from it.
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('b')).toBeNull();
  });
});
