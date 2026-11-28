import { describe, expect, it } from 'vitest';
import { formatVersionStatusTag, pickDefaultVersion, sortVersionsByOrder } from '../versionSort';

describe('versionSort & publication status helpers', () => {
  it('picks complete non-room-pending version over room-pending, partial, and empty drafts when none is current', () => {
    const versions = sortVersionsByOrder([
      { id: 5, version_label: 'V5', is_current: false, slots_count: 1000, publication_status: 'LEGACY_UNSNAPSHOTTED' },
      { id: 89, version_label: 'V89', is_current: false, slots_count: 195, publication_status: 'SCOPED_PARTIAL', sections_covered: 5, total_active_sections: 44 },
      { id: 90, version_label: 'V90', is_current: false, slots_count: 1622, publication_status: 'COMPLETE_READY', sections_covered: 44, total_active_sections: 44 },
      { id: 91, version_label: 'V91', is_current: false, slots_count: 1622, publication_status: 'CLASS_COMPLETE_ROOM_PENDING', is_room_pending: true },
      { id: 92, version_label: 'V92', is_current: false, slots_count: 0, publication_status: 'EMPTY' },
    ]);

    expect(pickDefaultVersion(versions)?.id).toBe(90);
    expect(formatVersionStatusTag(versions[1])).toBe(' • Partial 5/44');
    expect(formatVersionStatusTag(versions[3])).toBe(' • Room-Pending');
    expect(formatVersionStatusTag(versions[4])).toBe(' • Empty');
  });

  it('always prefers an active is_current version over later drafts', () => {
    const versions = [
      { id: 5, version_label: 'V5', is_current: true, slots_count: 1000 },
      { id: 91, version_label: 'V91', is_current: false, slots_count: 1622, publication_status: 'COMPLETE_READY' },
    ];
    expect(pickDefaultVersion(versions)?.id).toBe(5);
  });
});
