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
  } catch {}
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

export const CONFIGURE_STORAGE_KEYS = [
  'vfstr_configure_tab',
  'vfstr_configure_version_search',
  // Faculty
  'vfstr_configure_faculty_search',
  'vfstr_configure_faculty_filter',
  'vfstr_configure_faculty_schedule_filter',
  'vfstr_configure_faculty_sort',
  'vfstr_configure_faculty_view',
  'vfstr_configure_faculty_page',
  'vfstr_configure_faculty_page_size',
  'vfstr_configure_faculty_modal_tab',
  // Rooms / Venues
  'vfstr_configure_rooms_search',
  'vfstr_configure_rooms_filter',
  'vfstr_configure_rooms_block_filter',
  'vfstr_configure_rooms_capacity_filter',
  'vfstr_configure_rooms_sort',
  'vfstr_configure_rooms_view',
  'vfstr_configure_rooms_page',
  'vfstr_configure_rooms_page_size',
  // Subjects / Curriculum
  'vfstr_configure_subjects_search',
  'vfstr_configure_subjects_filter',
  'vfstr_configure_subjects_sort',
  'vfstr_configure_subjects_view',
  'vfstr_configure_subjects_page',
  'vfstr_configure_subjects_page_size',
  // Sections
  'vfstr_configure_sections_search',
  'vfstr_configure_sections_year_filter',
  'vfstr_configure_sections_branch_filter',
  'vfstr_configure_sections_sort',
  'vfstr_configure_sections_view',
  'vfstr_configure_sections_page',
  'vfstr_configure_sections_page_size',
  // Teaching Assignments
  'vfstr_configure_assignments_section_id',
  'vfstr_configure_assignments_filters',
  'vfstr_configure_assignments_course_search',
  'vfstr_configure_assignments_course_filter',
  'vfstr_configure_assignments_sort',
  'vfstr_configure_assignments_view',
  'vfstr_configure_assignments_workload_scope',
  // Institution & Time
  'vfstr_configure_inst_resource',
  'vfstr_configure_inst_search',
  'vfstr_configure_inst_day_filter',
  'vfstr_configure_inst_status_filter',
  'vfstr_configure_inst_sort',
  'vfstr_configure_inst_view',
  'vfstr_configure_inst_page_size',
  'vfstr_configure_inst_timeslot_tab',
  'vfstr_configure_inst_calendar_year_id',
  'vfstr_configure_inst_page',
  // Import & Export / Bulk state
  'vfstr_configure_imports_task',
  'vfstr_configure_imports_entity',
  'vfstr_configure_bulk_resource',
  'vfstr_configure_bulk_query',
  'vfstr_configure_bulk_sort',
  'vfstr_configure_bulk_status_filter',
  // Data Readiness
  'vfstr_configure_readiness_query',
  'vfstr_configure_readiness_group',
  'vfstr_configure_readiness_year',
  'vfstr_configure_readiness_branch',
  'vfstr_configure_readiness_section',
  'vfstr_configure_readiness_issue_type',
  'vfstr_configure_readiness_severity',
  'vfstr_configure_readiness_sort',
  'vfstr_configure_readiness_view',
  'vfstr_configure_readiness_page',
] as const;

export function getSavedEnum<T extends string>(
  storageKey: string,
  allowed: readonly T[],
  fallback: T,
): T {
  const raw = getSavedState(storageKey, undefined, '');
  return (allowed as readonly string[]).includes(raw) ? (raw as T) : fallback;
}

export function getSavedPositiveInt(storageKey: string): number | null {
  const raw = getSavedState(storageKey, undefined, '');
  if (!raw) return null;
  const parsed = Number(raw);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
}

export function saveJsonState(storageKey: string, value: unknown): void {
  if (typeof window === 'undefined') return;
  try {
    if (value === null || value === undefined) {
      localStorage.removeItem(storageKey);
    } else {
      localStorage.setItem(storageKey, JSON.stringify(value));
    }
  } catch (err) {
    console.warn('[Persistence] Unable to write JSON state:', err);
  }
}

export function getSavedJsonState<T>(storageKey: string, fallback: T): T {
  if (typeof window === 'undefined') return fallback;
  try {
    const raw = localStorage.getItem(storageKey);
    if (!raw) return fallback;
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

/** Clear IDs and filters that may refer to records from the previous tenant. */
export function clearTenantScopedSelections(): void {
  if (typeof window === 'undefined') return;
  clearActiveVersion();
  for (const key of [
    'vfstr_selected_section',
    'vfstr_selected_faculty_id',
    'vfstr_selected_cohort',
    'vfstr_selected_room_code',
    'vfstr_selected_subject_code',
    'vfstr_schedule_compare_section',
    'vfstr_schedule_selected_cohort',
    'vfstr_schedule_year_filter',
    'vfstr_schedule_branch_filter',
    'vfstr_schedule_faculty_dept',
    'vfstr_schedule_faculty_cadre',
    'vfstr_schedule_grid_search',
    'vfstr_schedule_faculty_search',
    'vfstr_schedule_inspector_search',
    'vfstr_grid_highlight_subject',
    'vfstr_wizard_base_version',
    'vfstr_wizard_year_filter',
    'vfstr_wizard_branch_filter',
    'vfstr_wizard_solve_job_id',
    'vfstr_schedule_solve_job_id',
    'vfstr_read_notification_ids',
    ...CONFIGURE_STORAGE_KEYS,
  ]) {
    try { window.localStorage.removeItem(key); } catch { /* persistence is optional */ }
  }
  try {
    const url = new URL(window.location.href);
    for (const key of [
      'section', 'section_id', 'faculty_id', 'room_code', 'room_id', 'subject_id', 'subject_code',
      'cohort', 'branch', 'branch_id', 'program_id', 'department_id', 'year', 'academic_year_id',
      'shift_code', 'shift_id', 'vid', 'tab', 'search', 'course_id', 'entity_id', 'entity_type',
    ]) {
      url.searchParams.delete(key);
    }
    window.history.replaceState(null, '', url.pathname + url.search);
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
