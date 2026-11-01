/**
 * Dynamic Academic Curriculum Catalog & Subject Title Resolver
 * VFSTR School of Computing and Informatics — Department of ACSE
 * 
 * Fetches and resolves courses dynamically from the PostgreSQL database (/api/v1/configure/subjects).
 * Eliminates all hardcoded subject codes and catalogs.
 */

import { Subject } from '@/lib/types';
import { timetableApi } from '@/lib/api';

// Universal non-course institutional activities
export const INSTITUTIONAL_SLOT_LABELS: Record<string, string> = {
  LIB: "Departmental Library",
  LIBRARY: "Departmental Library",
  COUNSELLING: "Student Mentoring & Counselling",
  COUNSELING: "Student Mentoring & Counselling",
  "SL/EL": "Self Learning / Experiential Learning",
  "SL_EL": "Self Learning / Experiential Learning",
  SL: "Self Learning",
  CRT: "Campus Recruitment Training",
  OE: "Open Elective",
  IDP: "Interdisciplinary Project",
  "MINORS_HONORS": "Global Minors / Honours Session",
};

// In-memory runtime cache of database subjects
let runtimeSubjectsCache: Map<string, string> | null = null;
let isFetchingCatalog = false;

/**
 * Initializes or refreshes the runtime subject catalog from PostgreSQL.
 */
export async function initializeSubjectCatalog(): Promise<Map<string, string>> {
  if (runtimeSubjectsCache && runtimeSubjectsCache.size > 0) {
    return runtimeSubjectsCache;
  }

  if (isFetchingCatalog) {
    return runtimeSubjectsCache || new Map();
  }

  isFetchingCatalog = true;
  try {
    const res = await timetableApi.getSubjects();
    const list = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
    const map = new Map<string, string>();

    for (const sub of list) {
      const code = String(sub.code || '').trim().toUpperCase();
      const title = String(sub.full_name || sub.name || '').trim();
      if (code && title) {
        map.set(code, title);
        // Also map normalized without punctuation
        map.set(code.replace(/[\s\-_]/g, ''), title);
      }
    }

    runtimeSubjectsCache = map;
    return map;
  } catch (err) {
    console.warn('[CurriculumCatalog] Failed to fetch live subjects from database:', err);
    return runtimeSubjectsCache || new Map();
  } finally {
    isFetchingCatalog = false;
  }
}

/**
 * Resolves course title dynamically from PostgreSQL database records.
 * 
 * Priority:
 * 1. Explicit title attached directly to the timetable slot entry (populated by solver/API)
 * 2. Active subjects array passed into component
 * 3. Runtime subjects cache loaded from PostgreSQL
 * 4. Institutional non-course activity labels (Library, Counselling, etc.)
 * 5. Clean course code fallback
 */
export function resolveSubjectTitle(
  code: string,
  explicitTitle?: string | null,
  activeSubjects?: Subject[]
): string {
  // 1. Explicit title already present on slot entry
  if (explicitTitle && explicitTitle.trim() !== '' && explicitTitle !== code) {
    return explicitTitle.trim();
  }

  if (!code) return '';
  const clean = code.trim().toUpperCase();
  const norm = clean.replace(/[\s\-_]/g, '');

  // 2. Active subjects passed directly from React state/props
  if (activeSubjects && activeSubjects.length > 0) {
    const found = activeSubjects.find((s) => {
      const sCode = String(s.code || '').trim().toUpperCase();
      const sName = String(s.name || s.full_name || '').trim().toUpperCase();
      return sCode === clean || sCode.replace(/[\s\-_]/g, '') === norm || sName === clean;
    });
    if (found) {
      const title = found.full_name || found.name;
      if (title) return title;
    }
  }

  // 3. Runtime cached database catalog
  if (runtimeSubjectsCache && runtimeSubjectsCache.size > 0) {
    if (runtimeSubjectsCache.has(clean)) return runtimeSubjectsCache.get(clean)!;
    if (runtimeSubjectsCache.has(norm)) return runtimeSubjectsCache.get(norm)!;
  }

  // 4. Institutional activity labels
  if (INSTITUTIONAL_SLOT_LABELS[clean]) {
    return INSTITUTIONAL_SLOT_LABELS[clean];
  }

  // 5. Handle standard suffixes (P) or (T)
  const baseCode = clean.replace(/\(P\)|\(T\)|-LAB/g, '').trim();
  if (activeSubjects && activeSubjects.length > 0) {
    const foundBase = activeSubjects.find((s) => {
      const sCode = String(s.code || '').trim().toUpperCase();
      return sCode === baseCode;
    });
    if (foundBase) {
      const title = foundBase.full_name || foundBase.name;
      if (title) {
        const suffix = clean.includes('(P)') ? ' Lab' : clean.includes('(T)') ? ' Tutorial' : '';
        return `${title}${suffix}`;
      }
    }
  }

  // Default fallback: return clean code
  return code;
}
