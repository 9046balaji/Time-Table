import { describe, expect, it } from 'vitest';
import { classifyWizardOutcome } from './wizardOutcome';

describe('classifyWizardOutcome', () => {
  it('does not treat unmeasured or unpersisted results as zero-clash success', () => {
    expect(classifyWizardOutcome({
      status: 'FAILED',
      validation_status: 'FAILED',
      persistence_status: 'FAILED',
      version_id: undefined,
      hard_violations: null,
      unscheduled_demand: null,
      is_complete: null,
      class_coverage_status: null,
      room_assignment_status: null,
    })).toBe('not_saved');
  });

  it('requires a committed version and exact complete zero-violation evidence', () => {
    expect(classifyWizardOutcome({
      status: 'SUCCESS',
      validation_status: 'VALIDATED',
      persistence_status: 'COMMITTED',
      version_id: 42,
      hard_violations: 0,
      unscheduled_demand: 0,
      is_complete: true,
      class_coverage_status: null,
      room_assignment_status: 'ASSIGNED',
    })).toBe('complete');
  });

  it('labels incomplete or partially measured committed versions as saved, not complete', () => {
    expect(classifyWizardOutcome({
      status: 'PARTIAL',
      validation_status: 'VALIDATED',
      persistence_status: 'COMMITTED',
      version_id: 42,
      hard_violations: null,
      unscheduled_demand: 0,
      is_complete: true,
      class_coverage_status: null,
      room_assignment_status: 'ASSIGNED',
    })).toBe('saved');
  });

  it('accepts only a committed, exact class-complete room-pending draft', () => {
    const receipt = {
      status: 'CLASS_COMPLETE_ROOM_PENDING',
      validation_status: 'ROOM_PENDING',
      persistence_status: 'COMMITTED',
      version_id: 42,
      hard_violations: 0,
      unscheduled_demand: 0,
      is_complete: true,
      class_coverage_status: 'COMPLETE',
      room_assignment_status: 'PENDING',
    } as const;
    expect(classifyWizardOutcome(receipt)).toBe('class_complete_room_pending');
    expect(classifyWizardOutcome({ ...receipt, unscheduled_demand: 1 })).toBe('not_saved');
    expect(classifyWizardOutcome({ ...receipt, persistence_status: 'FAILED' })).toBe('not_saved');
    expect(classifyWizardOutcome({ ...receipt, class_coverage_status: 'INCOMPLETE' })).toBe('not_saved');
  });

  it('accepts exact source-demand class coverage when room checks are out of scope', () => {
    const receipt = {
      status: 'PROVISIONAL_CLASS_COVERAGE_ONLY',
      validation_status: 'CLASS_COVERAGE_ONLY',
      persistence_status: 'COMMITTED',
      version_id: 43,
      hard_violations: null,
      unscheduled_demand: 0,
      is_complete: true,
      class_coverage_status: 'COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND',
      room_assignment_status: 'OUT_OF_SCOPE',
    } as const;
    expect(classifyWizardOutcome(receipt)).toBe('class_coverage_only');
    expect(classifyWizardOutcome({ ...receipt, unscheduled_demand: 1 })).toBe('not_saved');
    expect(classifyWizardOutcome({ ...receipt, persistence_status: 'FAILED' })).toBe('not_saved');
  });
});
