import type { WizardGenerationResponse } from '@/lib/types';

export type WizardOutcome = 'complete' | 'class_complete_room_pending' | 'class_coverage_only' | 'saved' | 'not_saved';

export function classifyWizardOutcome(
  response: Pick<WizardGenerationResponse,
    'status' | 'validation_status' | 'persistence_status' | 'version_id' | 'hard_violations' | 'unscheduled_demand' | 'is_complete' | 'class_coverage_status' | 'room_assignment_status'>,
): WizardOutcome {
  if (['FAILED', 'INFEASIBLE', 'TIMEOUT', 'CANCELLED'].includes(response.status.toUpperCase())) return 'not_saved';

  const committedClassCompleteDraft = response.status === 'CLASS_COMPLETE_ROOM_PENDING'
    && response.class_coverage_status === 'COMPLETE'
    && response.room_assignment_status === 'PENDING'
    && response.validation_status === 'ROOM_PENDING'
    && response.persistence_status === 'COMMITTED'
    && response.version_id != null
    && response.is_complete === true
    && response.hard_violations === 0
    && response.unscheduled_demand === 0;
  if (committedClassCompleteDraft) return 'class_complete_room_pending';

  const committedClassCoverageOnly = response.status === 'PROVISIONAL_CLASS_COVERAGE_ONLY'
    && response.class_coverage_status === 'COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND'
    && response.room_assignment_status === 'OUT_OF_SCOPE'
    && response.validation_status === 'CLASS_COVERAGE_ONLY'
    && response.persistence_status === 'COMMITTED'
    && response.version_id != null
    && response.is_complete === true
    && response.unscheduled_demand === 0;
  if (committedClassCoverageOnly) return 'class_coverage_only';

  const persistedAndValidated = response.validation_status === 'VALIDATED'
    && response.persistence_status === 'COMMITTED'
    && response.version_id != null;
  if (!persistedAndValidated) return 'not_saved';

  return response.is_complete === true
    && response.hard_violations === 0
    && response.unscheduled_demand === 0
    ? 'complete'
    : 'saved';
}
