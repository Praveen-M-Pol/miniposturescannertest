import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { ScoreBadge, StatusBadge } from './Badges';

describe('ScoreBadge', () => {
  it('shows N/A when the score is null', () => {
    render(<ScoreBadge score={null} />);
    expect(screen.getByText('N/A')).toBeInTheDocument();
    expect(screen.getByLabelText('Score not available')).toBeInTheDocument();
  });

  it('shows the score with one decimal place', () => {
    render(<ScoreBadge score={60} />);
    expect(screen.getByText('60.0')).toBeInTheDocument();
  });
});

describe('StatusBadge', () => {
  it('uses a readable label', () => {
    render(<StatusBadge status="CANNOT_SCAN" />);
    expect(screen.getByText('Cannot scan')).toBeInTheDocument();
  });
});
