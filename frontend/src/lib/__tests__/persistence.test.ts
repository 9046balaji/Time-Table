import { beforeEach, describe, expect, it } from 'vitest';
import {
  CONFIGURE_STORAGE_KEYS,
  clearTenantScopedSelections,
  getActiveVersion,
  getActiveVersionMeta,
  getSavedEnum,
  getSavedJsonState,
  getSavedPositiveInt,
  resolvePreferredVersion,
  saveActiveVersion,
  saveJsonState,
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

  it('clears tenant-bound IDs and deep-link selections after an institution switch', () => {
    window.localStorage.setItem('vfstr_selected_section', 'SEC-A');
    window.localStorage.setItem('vfstr_selected_cohort', 'BRANCH_X_YEAR_4');
    window.localStorage.setItem('vfstr_wizard_solve_job_id', 'old-tenant-job');
    saveActiveVersion(297, 'version_id', 'V126');
    window.history.replaceState(null, '', '/schedule?version_id=297&section=SEC-A&branch=OLD');

    clearTenantScopedSelections();

    expect(window.localStorage.getItem('vfstr_selected_section')).toBeNull();
    expect(window.localStorage.getItem('vfstr_selected_cohort')).toBeNull();
    expect(window.localStorage.getItem('vfstr_wizard_solve_job_id')).toBeNull();
    expect(getActiveVersion()).toBe('');
    expect(window.location.search).toBe('');
  });

  it('clears all Data Management configure keys and deep-link params on tenant switch', () => {
    for (const key of CONFIGURE_STORAGE_KEYS) {
      window.localStorage.setItem(key, 'persisted-value');
    }
    window.history.replaceState(null, '', '/configure?tab=rooms&search=LAB&course_id=42&entity_id=7&entity_type=combined_cohort');

    clearTenantScopedSelections();

    for (const key of CONFIGURE_STORAGE_KEYS) {
      expect(window.localStorage.getItem(key)).toBeNull();
    }
    expect(window.location.search).toBe('');
  });

  it('validates enum, positive int, and JSON persistence helpers safely', () => {
    window.localStorage.setItem('enum_key', 'INVALID');
    expect(getSavedEnum('enum_key', ['grid', 'table'] as const, 'table')).toBe('table');
    window.localStorage.setItem('enum_key', 'grid');
    expect(getSavedEnum('enum_key', ['grid', 'table'] as const, 'table')).toBe('grid');

    window.localStorage.setItem('int_key', '0');
    expect(getSavedPositiveInt('int_key')).toBeNull();
    window.localStorage.setItem('int_key', '3');
    expect(getSavedPositiveInt('int_key')).toBe(3);

    saveJsonState('json_key', { search: 'CSE', year: '2' });
    expect(getSavedJsonState('json_key', {})).toEqual({ search: 'CSE', year: '2' });
    window.localStorage.setItem('json_key', '{broken');
    expect(getSavedJsonState('json_key', { search: '' })).toEqual({ search: '' });
  });
});
