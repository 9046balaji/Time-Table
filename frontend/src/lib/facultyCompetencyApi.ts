import { authenticatedFetch } from './auth';
import { getApiBaseUrl } from './api';

export type FacultyCompetencyComponent = 'L' | 'T' | 'P';
export type FacultyCompetencyRating = 0 | 0.7 | 1;

export interface FacultyCompetencyItem {
  subject_id: number;
  component: FacultyCompetencyComponent;
  rating: FacultyCompetencyRating;
}

interface FacultyCompetencyCollection {
  faculty_id: number;
  items: FacultyCompetencyItem[];
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await authenticatedFetch(new URL(path, getApiBaseUrl()), init);
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json() as { detail?: string | { message?: string } };
      if (typeof body.detail === 'string') detail = body.detail;
      else if (body.detail?.message) detail = body.detail.message;
    } catch {
      // Keep the HTTP status message when the server did not return JSON.
    }
    throw new Error(detail);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function facultyCompetencyPath(facultyId: number): string {
  return `/api/v1/configure/faculty/${facultyId}/competencies`;
}

export const facultyCompetencyApi = {
  list: (facultyId: number) =>
    requestJson<FacultyCompetencyCollection>(facultyCompetencyPath(facultyId)),
  patch: (facultyId: number, items: FacultyCompetencyItem[]) =>
    requestJson<FacultyCompetencyCollection>(facultyCompetencyPath(facultyId), {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ items }),
    }),
  remove: (facultyId: number, subjectId: number, component: FacultyCompetencyComponent) =>
    requestJson<void>(`${facultyCompetencyPath(facultyId)}/${subjectId}/${component}`, {
      method: 'DELETE',
    }),
};
