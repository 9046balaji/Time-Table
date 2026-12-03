import type { AnalyticsAuditHistory } from '@/lib/analyticsTypes';

export type AuditHistoryStatus = 'loading' | 'available' | 'empty' | 'unavailable';

interface AuditHistoryPanelProps {
  history: AnalyticsAuditHistory | null;
  status: AuditHistoryStatus;
}

const statusCopy: Record<Exclude<AuditHistoryStatus, 'available'>, string> = {
  loading: 'Loading audit history…',
  empty: 'No persisted audit exists for this version yet.',
  unavailable: 'Audit history is unavailable. Try refreshing the page.',
};

export function AuditHistoryPanel({ history, status }: AuditHistoryPanelProps) {
  if (status !== 'available' || !history?.latest) {
    return (
      <p className="mt-3 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3 text-xs text-[#64748d] dark:text-[#8a8f98]" role={status === 'unavailable' ? 'alert' : 'status'}>
        {statusCopy[status === 'available' ? 'empty' : status]}
      </p>
    );
  }

  return (
    <>
      <div className="mt-3 grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Latest status</span><strong className="mt-1 block text-[#0d253d] dark:text-[#f7f8f8]">{history.latest.status.toUpperCase()}</strong></div>
        <div className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Rule coverage</span><strong className="mt-1 block text-[#0d253d] dark:text-[#f7f8f8]">{history.latest.rule_coverage.evaluated.length}/{history.latest.rule_coverage.required.length} required rules</strong></div>
        <div className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Hard findings</span><strong className="mt-1 block text-[#0d253d] dark:text-[#f7f8f8]">{history.latest.summary.hard_violations ?? 'Not measured'}</strong></div>
        <div className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Evidence SHA-256</span><code className="mt-1 block truncate text-[#0d253d] dark:text-[#f7f8f8]" title={history.latest.evidence_sha256}>{history.latest.evidence_sha256.slice(0, 16)}…</code></div>
      </div>
      {history.runs.length > 1 && <p className="mt-2 text-xs text-[#64748d] dark:text-[#8a8f98]">{history.runs.length} recent audit runs are retained for this version.</p>}
    </>
  );
}
