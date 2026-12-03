import '@testing-library/jest-dom/vitest';
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { AuditHistoryPanel } from './AuditHistoryPanel';
import type { AnalyticsAuditHistory } from '@/lib/analyticsTypes';

const emptyHistory: AnalyticsAuditHistory = { latest: null, runs: [] };

const historyWithRun: AnalyticsAuditHistory = {
  latest: {
    audit_run_key: 'audit-1',
    timetable_version_id: 42,
    status: 'partial',
    checker_name: 'ConflictChecker',
    checker_version: 'v1',
    policy_sha256: 'policy-hash',
    source_sha256: 'source-hash',
    evidence_sha256: '0123456789abcdef0123456789abcdef',
    rule_coverage: { required: ['HC-01', 'HC-02'], evaluated: ['HC-01'], complete: false },
    summary: { hard_violations: 3 },
    started_at: '2026-12-02T00:00:00Z',
    completed_at: '2026-12-02T00:00:01Z',
  },
  runs: [],
};

describe('AuditHistoryPanel', () => {
  it('distinguishes unavailable history from an empty audit history', () => {
    const { rerender } = render(<AuditHistoryPanel history={null} status="unavailable" />);

    expect(screen.getByRole('alert')).toHaveTextContent('Audit history is unavailable');
    expect(screen.queryByText('No persisted audit exists for this version yet.')).not.toBeInTheDocument();

    rerender(<AuditHistoryPanel history={emptyHistory} status="empty" />);
    expect(screen.getByRole('status')).toHaveTextContent('No persisted audit exists for this version yet.');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('renders measured evidence when a saved audit exists', () => {
    render(<AuditHistoryPanel history={historyWithRun} status="available" />);

    expect(screen.getByText('PARTIAL')).toBeInTheDocument();
    expect(screen.getByText('1/2 required rules')).toBeInTheDocument();
    expect(screen.getByText('3')).toBeInTheDocument();
    expect(screen.getByText('0123456789abcdef…')).toBeInTheDocument();
  });
});
