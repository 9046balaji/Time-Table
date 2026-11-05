import { timetableApi } from './api';

/** Fetch committed dependencies before presenting the destructive confirmation. */
export async function confirmMasterDeletion(entityType: string, entityId: number, label: string): Promise<boolean> {
  const { data } = await timetableApi.getMasterImpact(entityType, entityId);
  const references = data.references.length
    ? data.references.map((item) => `${item.count} · ${item.relationship.replaceAll('_', ' ')}`).join('\n')
    : 'No recorded dependencies.';
  const versions = data.affected_versions.length
    ? `${data.affected_versions.length} potentially affected timetable versions.`
    : 'No affected timetable versions recorded.';
  return window.confirm(`Delete ${label}?\n\n${references}\n${versions}\n\nThe server will recheck dependencies before deleting. Referenced records may need reassignment or deactivation instead.`);
}
