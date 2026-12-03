/**
 * State Persistence & URL Synchronization Helper
 * VFSTR ACSE Automated Timetable Scheduler Platform
 *
 * Guarantees persistent active state across browser refreshes (F5 / reload).
 * Synchronizes selected sections, cohorts, tabs, view modes, versions, and filter selections
 * with both localStorage and browser URL Search Parameters.
 */

export function saveState(storageKey: string, value: string | number | null | undefined, urlParamKey?: string): void {
  if (typeof window === 'undefined') return;
  try {
    if (value !== null && value !== undefined && value !== '') {
      localStorage.setItem(storageKey, String(value));
      if (urlParamKey) {
        const url = new URL(window.location.href);
        url.searchParams.set(urlParamKey, String(value));
        window.history.replaceState(null, '', url.pathname + url.search);
      }
    } else {
      localStorage.removeItem(storageKey);
      if (urlParamKey) {
        const url = new URL(window.location.href);
        url.searchParams.delete(urlParamKey);
        window.history.replaceState(null, '', url.pathname + url.search);
      }
    }
  } catch (err) {
    console.warn('[Persistence] Unable to write state:', err);
  }
}

export function getSavedState<T extends string = string>(storageKey: string, urlParamKey?: string, fallback: T = '' as T): T {
  if (typeof window === 'undefined') return fallback;
  try {
    if (urlParamKey) {
      const urlVal = new URLSearchParams(window.location.search).get(urlParamKey);
      if (urlVal && urlVal.trim() !== '') return urlVal.trim() as T;
    }
    const storageVal = localStorage.getItem(storageKey);
    if (storageVal && storageVal.trim() !== '') return storageVal.trim() as T;
  } catch (err) {
    console.warn('[Persistence] Unable to read state:', err);
  }
  return fallback;
}

export const GLOBAL_VERSION_STORAGE_KEY = 'vfstr_active_version';
export const GLOBAL_VERSION_LABEL_KEY   = 'vfstr_active_version_label';
export const GLOBAL_VERSION_TS_KEY      = 'vfstr_active_version_ts';

/**
 * Saves active selected timetable version globally across Dashboard, Schedule Workbench, Analytics, and Exports.
 * Also persists version_label and created_at_ist so the TopBar badge can show the full label without an API call.
 */
export function saveActiveVersion(
  versionId: string | number | null | undefined,
  urlParamKey = 'version_id',
  versionLabel?: string | null,
  createdAtIst?: string | null,
): void {
  if (!versionId) return;
  const strVal = String(versionId);
  const prevId = typeof window !== 'undefined' ? getSavedState(GLOBAL_VERSION_STORAGE_KEY, undefined, '') : '';
  const idChanged = Boolean(prevId && prevId !== strVal);

  saveState(GLOBAL_VERSION_STORAGE_KEY, strVal, urlParamKey || undefined);
  saveState('vfstr_dashboard_version', strVal);
  saveState('vfstr_selected_version_id', strVal);
  saveState('vfstr_selected_version', strVal);
  saveState('vfstr_schedule_version', strVal);
  saveState('vfstr_analytics_version', strVal);
  saveState('vfstr_export_version', strVal);

  // Persist human-readable label & timestamp for TopBar badge; clear stale meta when ID changes without new meta
  let resolvedLabel = '';
  let resolvedTs = '';
  if (versionLabel) {
    saveState(GLOBAL_VERSION_LABEL_KEY, versionLabel);
    resolvedLabel = versionLabel;
  } else if (idChanged) {
    saveState(GLOBAL_VERSION_LABEL_KEY, '');
  } else {
    resolvedLabel = getSavedState(GLOBAL_VERSION_LABEL_KEY, undefined, '');
  }

  if (createdAtIst) {
    saveState(GLOBAL_VERSION_TS_KEY, createdAtIst);
    resolvedTs = createdAtIst;
  } else if (idChanged) {
    saveState(GLOBAL_VERSION_TS_KEY, '');
  } else {
    resolvedTs = getSavedState(GLOBAL_VERSION_TS_KEY, undefined, '');
  }

  // Notify same-tab listeners (TopBar badge) immediately
  try {
    window.dispatchEvent(new CustomEvent('vfstr-version-change', {
      detail: { id: strVal, label: resolvedLabel, ts: resolvedTs },
    }));
  } catch (_) {}
}

/** Clear globally cached version choices when the authenticated tenant changes. */
export function clearActiveVersion(): void {
  if (typeof window === 'undefined') return;
  for (const key of [
    GLOBAL_VERSION_STORAGE_KEY,
    GLOBAL_VERSION_LABEL_KEY,
    GLOBAL_VERSION_TS_KEY,
    'vfstr_dashboard_version',
    'vfstr_selected_version_id',
    'vfstr_selected_version',
    'vfstr_schedule_version',
    'vfstr_analytics_version',
    'vfstr_export_version',
  ]) {
    try { localStorage.removeItem(key); } catch { /* best effort */ }
  }
  try {
    const url = new URL(window.location.href);
    url.searchParams.delete('version_id');
    window.history.replaceState(null, '', url.pathname + url.search);
    window.dispatchEvent(new CustomEvent('vfstr-version-change', { detail: { id: '', label: '', ts: '' } }));
  } catch { /* persistence is optional in restricted browser contexts */ }
}

/**
 * Resolves the active version with strict precedence:
 * 1. Explicit URL parameter (`urlVersionId`)
 * 2. Persisted user selection in localStorage (`getActiveVersion`)
 * 3. Default fallback (`fallbackPicker`) or first item
 */
export function resolvePreferredVersion<T extends { id: number }>(
  versions: T[],
  urlVersionId?: string | null,
  fallbackPicker?: (list: T[]) => T | undefined,
): T | undefined {
  if (!versions.length) return undefined;
  if (urlVersionId) {
    const fromUrl = versions.find((v) => String(v.id) === String(urlVersionId));
    if (fromUrl) return fromUrl;
  }
  const saved = getActiveVersion('');
  if (saved) {
    const fromStorage = versions.find((v) => String(v.id) === String(saved));
    if (fromStorage) return fromStorage;
  }
  return (fallbackPicker ? fallbackPicker(versions) : undefined) || versions[0];
}

/**
 * Retrieves globally active selected timetable version from URL parameters, localStorage, or fallback.
 */
export function getActiveVersion(fallbackId: string | number = ''): string {
  const primary = getSavedState(GLOBAL_VERSION_STORAGE_KEY, 'version_id', '');
  if (primary) return primary;
  const dash = getSavedState('vfstr_dashboard_version', 'version_id', '');
  if (dash) return dash;
  const selId = getSavedState('vfstr_selected_version_id', 'version_id', '');
  if (selId) return selId;
  const sel = getSavedState('vfstr_selected_version', 'version_id', '');
  if (sel) return sel;
  const sch = getSavedState('vfstr_schedule_version', 'version_id', '');
  if (sch) return sch;
  const ana = getSavedState('vfstr_analytics_version', 'version_id', '');
  if (ana) return ana;
  const exp = getSavedState('vfstr_export_version', 'version_id', '');
  if (exp) return exp;
  return String(fallbackId);
}

/**
 * Returns the persisted version label and IST timestamp for display in TopBar and other badges.
 * These are written by saveActiveVersion() whenever any page selects a version.
 */
export function getActiveVersionMeta(): { label: string; ts: string } {
  const label = getSavedState(GLOBAL_VERSION_LABEL_KEY, undefined, '');
  const ts    = getSavedState(GLOBAL_VERSION_TS_KEY, undefined, '');
  return { label, ts };
}
