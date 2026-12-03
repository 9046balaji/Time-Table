import { describe, expect, it } from 'vitest';
import { describeTimetableNotificationOutcome, resolveTimetableChangeSetState } from '../timetableNotificationOutcome';

describe('describeTimetableNotificationOutcome', () => {
  it('reports console mode as simulation with zero delivered', () => {
    const outcome = describeTimetableNotificationOutcome({
      status: 'SIMULATED', delivered_count: 0, simulated_count: 3, failed_count: 0,
    });
    expect(outcome.kind).toBe('info');
    expect(outcome.message).toContain('no WhatsApp messages were sent');
    expect(outcome.message).not.toContain('delivered');
  });

  it('shows delivered and simulated counts separately for partial outcomes', () => {
    const outcome = describeTimetableNotificationOutcome({
      status: 'PARTIAL', delivered_count: 1, simulated_count: 2, failed_count: 1,
    });
    expect(outcome.message).toBe('1 delivered; 2 simulated; 1 failed or skipped.');
  });

  it('warns about ambiguous outcomes and does not call them successful', () => {
    const outcome = describeTimetableNotificationOutcome({
      status: 'PROCESSING', delivered_count: 1, pending_count: 1, outcome_unknown: true,
    });
    expect(outcome.kind).toBe('warning');
    expect(outcome.title).toContain('needs review');
    expect(outcome.message).toContain('Do not resend');
  });

  it('distinguishes provider acceptance from confirmed delivery', () => {
    const outcome = describeTimetableNotificationOutcome({
      status: 'PROCESSING', accepted_count: 2, pending_count: 2,
      delivery_confirmation_pending: true,
    });
    expect(outcome.kind).toBe('warning');
    expect(outcome.message).toContain('accepted by the provider');
    expect(outcome.message).toContain('delivery is unconfirmed');
  });
});

describe('resolveTimetableChangeSetState', () => {
  it('surfaces an ambiguous in-flight dispatch without enabling another send', () => {
    expect(resolveTimetableChangeSetState({
      change_set_id: null,
      outcome_unknown: true,
    })).toEqual({
      pendingId: null,
      outcomeUnknown: true,
      statusUnavailable: false,
      showNotice: true,
      canDispatch: false,
    });
  });

  it('keeps normal pending change sets dispatchable', () => {
    expect(resolveTimetableChangeSetState({ change_set_id: 42 })).toEqual({
      pendingId: 42,
      outcomeUnknown: false,
      statusUnavailable: false,
      showNotice: true,
      canDispatch: true,
    });
  });

  it('surfaces an unavailable status lookup and disables dispatch', () => {
    expect(resolveTimetableChangeSetState({
      change_set_id: 42,
      status_unavailable: true,
    })).toEqual({
      pendingId: 42,
      outcomeUnknown: false,
      statusUnavailable: true,
      showNotice: true,
      canDispatch: false,
    });
  });
});
