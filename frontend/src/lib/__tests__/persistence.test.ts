import { beforeEach, describe, expect, it } from 'vitest';
import {
  getActiveVersion,
  getActiveVersionMeta,
  resolvePreferredVersion,
  saveActiveVersion,
} from '../persistence';
import { pickDefaultVersion } from '../versionSort';

describe('Global Version Persistence & Resolution', () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState(null, '', '/');
  });

  it('retains user-selected version instead of snapping back to is_current V89', () => {
    const versions = [
      { id: 260, version_label: 'V89', is_current: true, slots_count: 1600, created_at_ist: '13-11-2026, 11:03:35 AM' },
      { id: 297, version_label: 'V126', is_current: false, slots_count: 1622, created_at_ist: '25-11-2026, 02:17:48 AM' },
    ];

    // User picks V126 (id=297)
    saveActiveVersion(297, 'version_id', 'V126', '25-11-2026, 02:17:48 AM');
    expect(getActiveVersion()).toBe('297');
    expect(getActiveVersionMeta()).toEqual({ label: 'V126', ts: '25-11-2026, 02:17:48 AM' });

    // Simulating page navigation / refresh without URL query param
    window.history.replaceState(null, '', '/configure');
    const resolved = resolvePreferredVersion(versions, null, pickDefaultVersion);
    expect(resolved?.id).toBe(297);
    expect(resolved?.version_label).toBe('V126');
  });

  it('clears stale V89 label/timestamp if saveActiveVersion switches ID without passing metadata', () => {
    saveActiveVersion(260, 'version_id', 'V89', '13-11-2026, 11:03:35 AM');
    expect(getActiveVersionMeta().label).toBe('V89');

    saveActiveVersion(297);
    expect(getActiveVersion()).toBe('297');
    expect(getActiveVersionMeta()).toEqual({ label: '', ts: '' });
  });

  it('falls back to pickDefaultVersion only when neither URL nor saved selection exists', () => {
    const versions = [
      { id: 260, version_label: 'V89', is_current: true, slots_count: 1600 },
      { id: 297, version_label: 'V126', is_current: false, slots_count: 1622 },
    ];
    const resolved = resolvePreferredVersion(versions, null, pickDefaultVersion);
    expect(resolved?.id).toBe(260);
  });
});
