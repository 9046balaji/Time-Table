import type { MasterReadiness } from '@/lib/types';

export function MasterReadinessCounts({ report }: { report: MasterReadiness }) {
  const errorCount = report.issues.filter((issue) => issue.severity === 'error').length;
  const approvalRequiredCount = report.issues.filter((issue) => issue.decision_status === 'UNRESOLVED_SOURCE_APPROVAL_REQUIRED').length;

  return (
    <div aria-label="Readiness counts" className="space-y-1.5">
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-[#273951] dark:text-slate-200">
        <span><strong className="font-bold tabular-nums">{report.issues.length}</strong> findings</span>
        <span><strong className="font-bold tabular-nums text-[#ea2261] dark:text-rose-300">{errorCount}</strong> errors</span>
        <span><strong className="font-bold tabular-nums text-amber-700 dark:text-amber-300">{approvalRequiredCount}</strong> require source approval</span>
      </div>
      <p className="text-[11px] leading-relaxed text-[#64748d] dark:text-slate-400">
        Severity and decision status are separate, overlapping counts; a finding may be both an error and require approval. Approval-required findings need a decision and are not automatically queued for approval.
      </p>
    </div>
  );
}
