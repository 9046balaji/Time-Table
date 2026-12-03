import type { FacultyAvailabilityState } from './facultyAvailabilityGrid';
import type { FacultyAvailabilityPolicy } from './facultyAvailabilityGrid';

export interface FacultyAvailabilityEnvelope {
  schema_version: 2;
  global: FacultyAvailabilityPolicy;
  scoped: Record<string, FacultyAvailabilityPolicy>;
}

export type FacultyAvailabilityValue = FacultyAvailabilityPolicy | FacultyAvailabilityEnvelope;

export const GLOBAL_FACULTY_AVAILABILITY_SCOPE = 'global';

export function facultyAvailabilityScopeKey(academicYearId: number, shiftCode: string): string {
  return `${academicYearId}:${shiftCode.trim().toUpperCase()}`;
}

export function isFacultyAvailabilityEnvelope(value: unknown): value is FacultyAvailabilityEnvelope {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
  const candidate = value as Partial<FacultyAvailabilityEnvelope>;
  return candidate.schema_version === 2
    && Boolean(candidate.global && typeof candidate.global === 'object' && !Array.isArray(candidate.global))
    && Boolean(candidate.scoped && typeof candidate.scoped === 'object' && !Array.isArray(candidate.scoped));
}

export function facultyAvailabilityGlobalPolicy(value: FacultyAvailabilityValue | null | undefined): FacultyAvailabilityPolicy {
  if (isFacultyAvailabilityEnvelope(value)) return value.global;
  return value ?? {};
}

export function facultyAvailabilityPolicyForScope(
  value: FacultyAvailabilityValue | null | undefined,
  scopeId: string,
): FacultyAvailabilityPolicy {
  if (!isFacultyAvailabilityEnvelope(value)) return value ?? {};
  if (scopeId === GLOBAL_FACULTY_AVAILABILITY_SCOPE) return value.global;
  return value.scoped[scopeId] ?? value.global;
}

export function setFacultyAvailabilityStateForScope(
  value: FacultyAvailabilityValue | null | undefined,
  scopeId: string,
  day: string,
  period: number,
  state: FacultyAvailabilityState,
  updatePolicy: (policy: FacultyAvailabilityPolicy, day: string, period: number, state: FacultyAvailabilityState) => FacultyAvailabilityPolicy,
): FacultyAvailabilityEnvelope {
  const current = isFacultyAvailabilityEnvelope(value)
    ? value
    : { schema_version: 2 as const, global: value ?? {}, scoped: {} };

  if (scopeId === GLOBAL_FACULTY_AVAILABILITY_SCOPE) {
    return { ...current, global: updatePolicy(current.global, day, period, state) };
  }

  // A scope starts with the effective global rule set. Persisting its own map
  // then makes later edits independent from global and all other scopes.
  const scopedPolicy = current.scoped[scopeId] ?? { ...current.global };
  return {
    ...current,
    scoped: { ...current.scoped, [scopeId]: updatePolicy(scopedPolicy, day, period, state) },
  };
}
