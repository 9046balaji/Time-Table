import { pickDefaultVersion, sortVersionsByOrder, type VersionLike } from '@/lib/versionSort';

export type AgentTimetableVersion = VersionLike & { id: number; created_at_ist?: string };

export function selectAgentTimetableVersion(
  payload: unknown,
  savedVersionId?: string | null,
): AgentTimetableVersion | null {
  if (!Array.isArray(payload)) {
    throw new Error('The timetable versions response has an unexpected format.');
  }

  const versions = payload.filter((value): value is AgentTimetableVersion => {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const id = (value as Record<string, unknown>).id;
    return typeof id === 'number' && Number.isSafeInteger(id) && id > 0;
  });
  if (versions.length !== payload.length) {
    throw new Error('The timetable versions response contains an invalid version record.');
  }
  if (versions.length === 0) return null;

  const sorted = sortVersionsByOrder(versions);
  const saved = savedVersionId
    ? sorted.find((version) => String(version.id) === savedVersionId)
    : undefined;
  return saved || pickDefaultVersion(sorted) || sorted[0];
}
