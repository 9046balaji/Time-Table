type ChangeSetDispatchResult = {
  status?: string;
  delivered_count?: number;
  simulated_count?: number;
  failed_count?: number;
  pending_count?: number;
  outcome_unknown?: boolean;
  accepted_count?: number;
  delivery_confirmation_pending?: boolean;
};

export function resolveTimetableChangeSetState(data: {
  change_set_id?: number | null;
  outcome_unknown?: boolean;
  status_unavailable?: boolean;
}) {
  const outcomeUnknown = data.outcome_unknown === true;
  const statusUnavailable = data.status_unavailable === true;
  const pendingId = Number.isInteger(data.change_set_id) ? Number(data.change_set_id) : null;
  return {
    pendingId,
    outcomeUnknown,
    statusUnavailable,
    showNotice: pendingId !== null || outcomeUnknown || statusUnavailable,
    canDispatch: pendingId !== null && !outcomeUnknown && !statusUnavailable,
  };
}

export function describeTimetableNotificationOutcome(result: ChangeSetDispatchResult) {
  const delivered = Number(result.delivered_count || 0);
  const simulated = Number(result.simulated_count || 0);
  const failed = Number(result.failed_count || 0);
  const pending = Number(result.pending_count || 0);
  const accepted = Number(result.accepted_count || 0);

  if (result.status === 'PROCESSING' || result.outcome_unknown === true || pending > 0) {
    return {
      kind: 'warning' as const,
      title: 'Timetable notification outcome needs review',
      message: result.delivery_confirmation_pending === true || accepted > 0
        ? `${pending} recipient outcome(s) are pending; ${accepted} request(s) were accepted by the provider, but delivery is unconfirmed. Do not resend until reconciled.`
        : `${pending} recipient outcome(s) are unknown. Do not resend until delivery is reconciled.`,
    };
  }

  if (result.status === 'SIMULATED') {
    return {
      kind: 'info' as const,
      title: 'Simulation Only',
      message: `${simulated} recipient(s) were simulated; no WhatsApp messages were sent.`,
    };
  }
  if (result.status === 'PARTIAL') {
    return {
      kind: 'warning' as const,
      title: 'Timetable notification partially processed',
      message: `${delivered} delivered; ${simulated} simulated; ${failed} failed or skipped.`,
    };
  }
  if (result.status === 'FAILED') {
    return {
      kind: 'warning' as const,
      title: 'Timetable notification failed',
      message: `${failed} recipient(s) could not be delivered.`,
    };
  }
  return {
    kind: 'success' as const,
    title: 'Timetable notification processed',
    message: `${delivered} recipient(s) delivered; ${failed} failed or skipped.`,
  };
}
