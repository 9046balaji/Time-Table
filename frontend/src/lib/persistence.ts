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
