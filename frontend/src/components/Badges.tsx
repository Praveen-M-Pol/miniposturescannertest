import { formatScore, scoreTone, STATUS_LABEL } from '../utils/format';

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className={`badge status-${status.toLowerCase()}`}>{STATUS_LABEL[status] ?? status}</span>
  );
}

export function SeverityBadge({ severity }: { severity: string }) {
  return <span className={`badge severity-${severity.toLowerCase()}`}>{severity}</span>;
}

export function ScoreBadge({ score, large = false }: { score: number | null | undefined; large?: boolean }) {
  const text = formatScore(score);
  return (
    <span
      className={`score score-${scoreTone(score)}${large ? ' score-large' : ''}`}
      aria-label={text === 'N/A' ? 'Score not available' : `Score ${text}`}
    >
      {text}
    </span>
  );
}
