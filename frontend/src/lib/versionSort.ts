export interface VersionLike {
  id: number;
  version_label?: string | null;
  is_current?: boolean;
  is_active?: boolean;
  slots_count?: number;
  entries_count?: number;
}

/**
 * Extract numeric version rank from a version_label (e.g. "V7", "V-14", "Version #89")
 * falling back to numeric `id` when no number is present in the label.
 */
export function extractVersionNumber(v: VersionLike): number {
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
 * prioritizes `is_current`, then `is_active`, then the highest-numbered version.
 */
export function pickDefaultVersion<T extends VersionLike>(versions: T[]): T | undefined {
  if (!versions.length) return undefined;
  return (
    versions.find((v) => v.is_current) ||
    versions.find((v) => v.is_active) ||
    versions[versions.length - 1]
  );
}
