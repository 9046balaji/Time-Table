export interface VersionLike {
  id: number;
  version_label?: string | null;
  created_at_ist?: string | null;
  is_current?: boolean;
  is_active?: boolean;
  slots_count?: number;
  entries_count?: number;
  publication_status?: string;
  sections_covered?: number;
  total_active_sections?: number;
  is_room_pending?: boolean;
}

/**
 * Format a concise status suffix for timetable version dropdown options.
 */
export function formatVersionStatusTag(v: VersionLike): string {
  if (v.publication_status === 'CLASS_COMPLETE_ROOM_PENDING' || v.is_room_pending) {
    return ' • Room-Pending';
  }
  if (v.publication_status === 'SCOPED_PARTIAL') {
    return ` • Partial ${v.sections_covered ?? 0}/${v.total_active_sections ?? 0}`;
  }
  if (v.publication_status === 'EMPTY' || ((v.slots_count ?? 1) === 0 && v.publication_status)) {
    return ' • Empty';
  }
  return '';
}

/**
 * Extract numeric version rank from a version_label (e.g. "V7", "V-14", "Version #89")
 * falling back to numeric `id` when no number is present in the label.
 */
function extractVersionNumber(v: VersionLike): number {
  const label = (v.version_label || '').trim();
  const match = label.match(/(?:^|\b|v|version\s*#?\s*-?)(\d+(?:\.\d+)?)/i);
  if (match && match[1]) {
    const parsed = Number(match[1]);
    if (Number.isFinite(parsed)) return parsed;
  }
  return Number(v.id) || 0;
}

/**
 * Sort timetable versions in ascending order by version number (V1, V2, ..., V7, ..., V89),
 * breaking ties by `id` ascending.
 */
export function sortVersionsByOrder<T extends VersionLike>(versions: T[]): T[] {
  return [...versions].sort((a, b) => {
    const numA = extractVersionNumber(a);
    const numB = extractVersionNumber(b);
    if (numA !== numB) return numA - numB;
    return (Number(a.id) || 0) - (Number(b.id) || 0);
  });
}

/**
 * Pick the default version when no saved/URL version is selected:
 * prioritizes `is_current`, then `is_active`, then highest-numbered COMPLETE_READY,
 * then complete non-room-pending, then non-empty versions over provisional/empty drafts.
 */
export function pickDefaultVersion<T extends VersionLike>(versions: T[]): T | undefined {
  if (!versions.length) return undefined;
  const nonEmpty = versions.filter(
    (v) => v.publication_status !== 'EMPTY' && (v.slots_count === undefined || v.slots_count > 0),
  );
  const reverse = [...versions].reverse();
  const reverseNonEmpty = [...nonEmpty].reverse();
  return (
    versions.find((v) => v.is_current) ||
    versions.find((v) => v.is_active) ||
    reverseNonEmpty.find((v) => v.publication_status === 'COMPLETE_READY') ||
    reverseNonEmpty.find(
      (v) =>
        !v.is_room_pending &&
        v.publication_status !== 'CLASS_COMPLETE_ROOM_PENDING' &&
        v.publication_status !== 'SCOPED_PARTIAL',
    ) ||
    reverseNonEmpty[0] ||
    reverse[0]
  );
}
