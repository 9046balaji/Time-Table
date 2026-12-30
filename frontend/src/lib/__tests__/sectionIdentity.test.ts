import { describe, expect, it } from 'vitest';
import { getSectionBranchCode, getSectionCohortKey, getSectionYearCode } from '../sectionIdentity';

describe('section identity helpers', () => {
  it('prefers configured branch and year metadata over names that resemble legacy branches', () => {
    const section = { name: 'II CS-BIO-A', branch: 'BIOLOGY', year_level: 5 };
    expect(getSectionBranchCode(section)).toBe('BIOLOGY');
    expect(getSectionYearCode(section)).toBe('V');
    expect(getSectionCohortKey(section)).toBe('V_BIOLOGY');
  });

  it('supports configured academic levels five and six without defaulting to year two', () => {
    expect(getSectionCohortKey({ name: 'Integrated Science Alpha', branch_code: 'SCI-X', year: 6 })).toBe('VI_SCI-X');
  });

  it('does not invent a branch or year when both structured metadata and supported legacy tokens are absent', () => {
    expect(getSectionBranchCode({ name: 'Level A - Section One' })).toBeUndefined();
    expect(getSectionYearCode({ name: 'Level A - Section One' })).toBeUndefined();
    expect(getSectionCohortKey({ name: 'Level A - Section One' })).toBeUndefined();
  });

  it('does not infer branch from the display name when the persisted branch relation is unavailable', () => {
    expect(getSectionBranchCode({ name: 'II AIML-X', branch_id: 77, branch_code: null, branch: null })).toBeUndefined();
  });

  it('does not infer year from the display name when an explicit year field is present but unsupported', () => {
    expect(getSectionYearCode({ name: 'IV AIML-A', year_level: 'Year not recorded' })).toBeUndefined();
    expect(getSectionYearCode({ name: 'IV AIML-A', year: 0 })).toBeUndefined();
  });
});
