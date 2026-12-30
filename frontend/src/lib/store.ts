import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';

export type ScheduleViewMode = 'matrix' | 'stack' | 'faculty' | 'compare' | 'inspector' | 'wizard';

interface AppState {
  // Navigation & Selection state
  selectedSection: string;
  selectedCohort: string;
  selectedVersionId: number;
  viewMode: ScheduleViewMode;
  selectedFacultyId: string | null;
  selectedRoomCode: string | null;
  selectedSubjectCode: string | null;

  // Actions
  setSelectedSection: (section: string) => void;
  setSelectedCohort: (cohort: string) => void;
  setSelectedVersionId: (versionId: number) => void;
  setViewMode: (mode: ScheduleViewMode) => void;
  setSelectedFacultyId: (facultyId: string | null) => void;
  setSelectedRoomCode: (roomCode: string | null) => void;
  setSelectedSubjectCode: (subjectCode: string | null) => void;
  clearTenantScopedSelectionState: () => void;
}

export const useAppStore = create<AppState>()(
  persist(
    (set) => ({
      selectedSection: '',
      selectedCohort: '',
      selectedVersionId: 0,
      viewMode: 'matrix',
      selectedFacultyId: null,
      selectedRoomCode: null,
      selectedSubjectCode: null,

      setSelectedSection: (section) => {
        if (typeof window !== 'undefined' && section) {
          try {
            localStorage.setItem('vfstr_selected_section', section);
          } catch {}
        }
        set({ selectedSection: section });
      },
      setSelectedCohort: (cohort) => {
        if (typeof window !== 'undefined' && cohort) {
          try {
            localStorage.setItem('vfstr_selected_cohort', cohort);
          } catch {}
        }
        set({ selectedCohort: cohort });
      },
      setSelectedVersionId: (versionId) => {
        if (typeof window !== 'undefined' && versionId) {
          try {
            localStorage.setItem('vfstr_selected_version_id', String(versionId));
          } catch {}
        }
        set({ selectedVersionId: versionId });
      },
      setViewMode: (mode) => {
        if (typeof window !== 'undefined' && mode) {
          try {
            localStorage.setItem('vfstr_view_mode', mode);
          } catch {}
        }
        set({ viewMode: mode });
      },
      setSelectedFacultyId: (facultyId) => {
        if (typeof window !== 'undefined' && facultyId) {
          try {
            localStorage.setItem('vfstr_selected_faculty_id', facultyId);
          } catch {}
        }
        set({ selectedFacultyId: facultyId });
      },
      setSelectedRoomCode: (roomCode) => {
        if (typeof window !== 'undefined' && roomCode) {
          try {
            localStorage.setItem('vfstr_selected_room_code', roomCode);
          } catch {}
        }
        set({ selectedRoomCode: roomCode });
      },
      setSelectedSubjectCode: (subjectCode) => {
        if (typeof window !== 'undefined' && subjectCode) {
          try {
            localStorage.setItem('vfstr_selected_subject_code', subjectCode);
          } catch {}
        }
        set({ selectedSubjectCode: subjectCode });
      },
      clearTenantScopedSelectionState: () => set({
        selectedSection: '',
        selectedCohort: '',
        selectedVersionId: 0,
        selectedFacultyId: null,
        selectedRoomCode: null,
        selectedSubjectCode: null,
      }),
    }),
    {
      name: 'vfstr_app_store',
      storage: createJSONStorage(() => localStorage),
    }
  )
);
