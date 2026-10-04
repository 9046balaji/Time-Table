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

/**
 * Saves active selected timetable version globally across Dashboard, Schedule Workbench, Analytics, and Exports.
 */
export function saveActiveVersion(versionId: string | number | null | undefined, urlParamKey = 'version_id'): void {
  if (!versionId) return;
  const strVal = String(versionId);
  saveState(GLOBAL_VERSION_STORAGE_KEY, strVal, urlParamKey);
  saveState('vfstr_dashboard_version', strVal);
  saveState('vfstr_selected_version_id', strVal);
  saveState('vfstr_selected_version', strVal);
  saveState('vfstr_schedule_version', strVal);
  saveState('vfstr_analytics_version', strVal);
  saveState('vfstr_export_version', strVal);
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

