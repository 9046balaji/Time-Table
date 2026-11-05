'use client';

import { formatApiError } from '@/lib/api-errors';
import React, { useState, useEffect, useMemo, useCallback } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import {
  Users, GraduationCap, Building2, BookOpen, Plus, Search, Filter,
  Upload, Download, CheckCircle2, AlertCircle, Edit, Trash2, X, Sparkles,
  Bot, Shield, Layers, FileSpreadsheet, Check, Info, Clock3
} from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { getSavedState, saveState, getActiveVersion, saveActiveVersion } from '@/lib/persistence';
import { Faculty, Room, Subject, Section, TimetableVersionInfo } from '@/lib/types';
import { FacultyMasterProfile } from '@/components/faculty/FacultyMasterProfile';
import { VenueMasterProfile } from '@/components/rooms/VenueMasterProfile';
import { CurriculumMasterProfile } from '@/components/subjects/CurriculumMasterProfile';
import { SectionMasterProfile } from '@/components/sections/SectionMasterProfile';
import { SectionSubjectAssignmentManager } from '@/components/sections/SectionSubjectAssignmentManager';
import { InstitutionalConfigurationManager } from '@/components/sections/InstitutionalConfigurationManager';
import { BulkMasterDataTools } from '@/components/sections/BulkMasterDataTools';
import { MasterDataReadiness } from '@/components/sections/MasterDataReadiness';
import { confirmDiscardMasterChanges } from '@/hooks/useDirtyForm';


import { toast } from '@/hooks/useToast';

type TabType = 'faculty' | 'rooms' | 'subjects' | 'sections' | 'assignments' | 'institution' | 'imports';

function getApiErrorMessage(error: unknown, fallback: string): string {
  return formatApiError(error, fallback);
}

export default function ConfigurePage() {
  const searchParams = useSearchParams();
  const urlTab = searchParams?.get('tab');
  const urlSearch = searchParams?.get('search');
  const urlVersionId = searchParams?.get('version_id');
  const urlSectionId = searchParams?.get('section_id');

  const [activeTab, setActiveTabState] = useState<TabType>('faculty');
  const workspace = activeTab === 'faculty' || activeTab === 'rooms' ? 'people' : activeTab === 'subjects' || activeTab === 'sections' || activeTab === 'assignments' ? 'curriculum' : 'institution';

  // Timetable Version State
  const [versions, setVersions] = useState<TimetableVersionInfo[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState<number | null>(() => {
    if (urlVersionId) return Number(urlVersionId);
    return null;
  });
  const [isClient, setIsClient] = useState(false);

  useEffect(() => {
    setIsClient(true);
    if (!urlVersionId) {
      const saved = getActiveVersion();
      if (saved) setSelectedVersionId(Number(saved));
    }
  }, [urlVersionId]);

  const setActiveTab = (tab: TabType, afterCommittedSave = false) => {
    if (!afterCommittedSave && tab !== activeTab && !confirmDiscardMasterChanges()) return;
    setActiveTabState(tab);
    saveState('vfstr_configure_tab', tab, 'tab');
  };

  // Restore saved active tab from URL query param or localStorage
  useEffect(() => {
    const saved = getSavedState('vfstr_configure_tab', 'tab', '');
    if (saved && ['faculty', 'rooms', 'subjects', 'sections', 'assignments', 'institution', 'imports'].includes(saved)) {
      setActiveTabState(saved as TabType);
    }
  }, []);

  // Sync active tab with URL query param if present
  useEffect(() => {
    if (urlTab && ['faculty', 'rooms', 'subjects', 'sections', 'assignments', 'institution', 'imports'].includes(urlTab)) {
      setActiveTabState(urlTab as TabType);
      saveState('vfstr_configure_tab', urlTab, 'tab');
    }
  }, [urlTab]);

  // Fetch Versions
  useEffect(() => {
    timetableApi.getVersions()
      .then((res) => {
        const vList = Array.isArray(res.data) && res.data.length > 0 ? res.data : [];
        if (!vList.length) {
          setVersions([]);
          return;
        }
        // Current version first, then active, then highest slots_count, then ID descending
        const sorted = [...vList].sort((a, b) => {
          const aCur = Boolean(a.is_current ?? a.is_active);
          const bCur = Boolean(b.is_current ?? b.is_active);
          if (aCur && !bCur) return -1;
          if (!aCur && bCur) return 1;
          const aAct = Boolean(a.is_active);
          const bAct = Boolean(b.is_active);
          if (aAct && !bAct) return -1;
          if (!aAct && bAct) return 1;
          const aSlots = a.slots_count || a.entries_count || 0;
          const bSlots = b.slots_count || b.entries_count || 0;
          if (bSlots !== aSlots) return bSlots - aSlots;
          return b.id - a.id;
        });
        setVersions(sorted);
        setSelectedVersionId((currentVersionId) => {
          if (currentVersionId) return currentVersionId;
          const active = sorted.find((v) => v.is_current) || sorted.find((v) => v.is_active) || sorted[0];
          if (active) {
            const label = active.version_label || `Version ${active.id}`;
            const ts = active.created_at_ist || '';
            saveActiveVersion(active.id, 'version_id', label, ts || undefined);
            return active.id;
          }
          return currentVersionId;
        });
      })
      .catch(() => setVersions([]));
  }, []);

  const selectedVersion = useMemo(() => {
    if (!versions.length) return null;
    return versions.find((v) => v.id === selectedVersionId) || versions.find((v) => v.is_current || v.is_active) || versions[0];
  }, [versions, selectedVersionId]);

  const activeVersionLabel = selectedVersion
    ? (selectedVersion.version_label ? `${selectedVersion.version_label}` : `Version ${selectedVersion.id}`)
    : (selectedVersionId ? `Version ${selectedVersionId}` : undefined);

  // Entity States
  const [facultyList, setFacultyList] = useState<Faculty[]>([]);
  const [roomList, setRoomList] = useState<Room[]>([]);
  const [subjectList, setSubjectList] = useState<Subject[]>([]);
  const [sectionList, setSectionList] = useState<Section[]>([]);
  const [assignmentFocusSectionId, setAssignmentFocusSectionId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [facultyLoadError, setFacultyLoadError] = useState<string | null>(null);
  const [roomLoadError, setRoomLoadError] = useState<string | null>(null);
  const [subjectLoadError, setSubjectLoadError] = useState<string | null>(null);
  const [sectionLoadError, setSectionLoadError] = useState<string | null>(null);



  const showToast = (message: string, type: 'success' | 'error' | 'info' = 'success') => {
    if (type === 'error') {
      toast.error('Configuration Error', message);
    } else if (type === 'info') {
      toast.info('Configuration Notice', message);
    } else {
      toast.success('Configuration Saved', message);
    }
  };

  // Fetch master data for the chosen version
  const fetchData = useCallback(async (vId?: number | null) => {
    setLoading(true);
    setFacultyLoadError(null);
    setRoomLoadError(null);
    setSubjectLoadError(null);
    setSectionLoadError(null);
    try {
      const vidParam = vId ?? undefined;
      const [facRes, roomRes, subRes, secRes] = await Promise.allSettled([
        timetableApi.getFaculty(vidParam),
        timetableApi.getRooms(vidParam),
        timetableApi.getSubjects(),
        timetableApi.getConfiguredSections(vidParam),
      ]);

      if (facRes.status === 'fulfilled' && Array.isArray(facRes.value.data)) {
        setFacultyList(facRes.value.data);
      } else {
        setFacultyList([]);
        setFacultyLoadError('Unable to retrieve faculty master data from the backend service.');
      }
      if (roomRes.status === 'fulfilled' && Array.isArray(roomRes.value.data)) {
        setRoomList(roomRes.value.data);
      } else {
        setRoomList([]);
        setRoomLoadError('Unable to retrieve venue and laboratory master data from the backend service.');
      }
      if (subRes.status === 'fulfilled' && Array.isArray(subRes.value.data)) {
        setSubjectList(subRes.value.data);
      } else {
        setSubjectList([]);
        setSubjectLoadError('Unable to retrieve curriculum courses from the backend service.');
      }
      if (secRes.status === 'fulfilled' && Array.isArray(secRes.value.data)) {
        setSectionList(secRes.value.data);
      } else {
        setSectionList([]);
        setSectionLoadError('Unable to retrieve student sections from the backend service.');
      }
    } catch (err) {
      console.error(err);
      setFacultyLoadError('Backend API is offline — no faculty master data is available.');
      setRoomLoadError('Backend API is offline — no venue master data is available.');
      setSubjectLoadError('Backend API is offline — no curriculum course data is available.');
      setSectionLoadError('Backend API is offline — no section data is available.');
      setFacultyList([]);
      setRoomList([]);
      setSubjectList([]);
      setSectionList([]);
      showToast('Backend API is offline — no master data available. Please start the backend server.', 'error');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData(selectedVersionId);
  }, [fetchData, selectedVersionId]);

  return (
    <div className="space-y-4 w-full max-w-full pb-8">
      {/* Unified Master Data Control Card (Header + Entity Navigation Tabs) */}
      <div className="bg-white dark:bg-slate-900 p-3.5 sm:p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm space-y-3">
        {/* Top Header Row */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-base sm:text-lg font-black text-slate-900 dark:text-white tracking-tight">
                {workspace === 'institution' ? 'Institution & Tools' : 'Master Data & Entity Configuration'}
              </h1>
              {workspace !== 'institution' && <span className="inline-flex items-center gap-1.5 px-2 py-0.5 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 rounded-md text-[10px] font-bold border border-blue-100 dark:border-blue-800">
                ACSE Scope • AY 2026-27 Sem I
              </span>}
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {workspace === 'institution' ? 'Manage academic structure, teaching time and configuration data.' : 'Configure Faculty Workload Caps, Venues, Curriculum Credits, and Cohort Sections'}
            </p>
          </div>

          <div className={`flex items-center gap-2.5 flex-wrap ${workspace === 'institution' ? 'hidden' : ''}`}>
            {/* Timetable Version Switcher */}
            {versions.length > 0 && (
              <div className="flex min-w-0 max-w-full items-center gap-1.5 bg-slate-50 dark:bg-slate-800/80 px-2.5 py-1 rounded-xl border border-slate-200 dark:border-slate-700">
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  Version:
                </span>
                <select
                  value={selectedVersionId || ''}
                  onChange={(e) => {
                    const newId = Number(e.target.value);
                    setSelectedVersionId(newId);
                    const v = versions.find((item) => item.id === newId);
                    const label = v?.version_label || `Version ${newId}`;
                    const ts = v?.created_at_ist || '';
                    saveActiveVersion(newId, 'version_id', label, ts || undefined);
                    showToast(`Metrics now use ${label}. Master records remain shared across versions.`);
                  }}
                  aria-label="Timetable metrics version"
                  className="min-w-0 max-w-full bg-transparent text-xs font-semibold text-blue-600 dark:text-blue-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 cursor-pointer pr-1"
                >
                  {versions.map((v) => {
                    const isActive = Boolean(v.is_current || v.is_active);
                    const dateStr = v.created_at_ist || '';
                    return (
                      <option key={v.id} value={v.id} className="bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200">
                        {v.version_label || `Version ${v.id}`}{isActive ? ' ★ (Active)' : ''}
                        {dateStr ? ` • ${dateStr}` : ''} — {v.slots_count || 0} slots
                      </option>
                    );
                  })}
                </select>
              </div>
            )}

            <Link
              href="/schedule"
              className="inline-flex items-center justify-center gap-1.5 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white px-3 py-1.5 rounded-xl font-bold text-xs shadow-sm transition-all cursor-pointer shrink-0"
            >
              <Bot className="w-3.5 h-3.5" /> Proceed to AI Solver Engine
            </Link>
          </div>
        </div>

        <nav aria-label="Master data workspaces" className="flex flex-wrap gap-2 border-t border-slate-200 pt-3 dark:border-slate-800">
          {([{ id: 'people', label: 'People & Places', tab: 'faculty' }, { id: 'curriculum', label: 'Curriculum & Cohorts', tab: 'subjects' }, { id: 'institution', label: 'Institution & Tools', tab: 'institution' }] as const).map((item) => <button key={item.id} type="button" aria-pressed={workspace === item.id} onClick={() => setActiveTab(item.tab)} className={`min-h-11 rounded-lg px-4 text-sm font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 ${workspace === item.id ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900' : 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800'}`}>{item.label}</button>)}
        </nav>
        <div className="grid grid-cols-1 gap-2 pt-2 sm:grid-cols-2 lg:grid-cols-3">
          {workspace === 'people' && <>
          <TabButton
            title="Faculty Instructors"
            count={facultyList.length}
            subtitle="Workload Caps &amp; Ranks"
            icon={<GraduationCap className="w-4 h-4 text-blue-600 dark:text-blue-400" />}
            active={activeTab === 'faculty'}
            onClick={() => setActiveTab('faculty')}
          />
          <TabButton
            title="Venues &amp; Labs"
            count={roomList.length}
            subtitle="Classrooms &amp; GPU Labs"
            icon={<Building2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />}
            active={activeTab === 'rooms'}
            onClick={() => setActiveTab('rooms')}
          />
          </>}
          {workspace === 'curriculum' && <>
          <TabButton
            title="Curriculum Courses"
            count={subjectList.length}
            subtitle="L-T-P Hours &amp; Room Rules"
            icon={<BookOpen className="w-4 h-4 text-purple-600 dark:text-purple-400" />}
            active={activeTab === 'subjects'}
            onClick={() => setActiveTab('subjects')}
          />
          <TabButton
            title="Student Sections"
            count={sectionList.length}
            subtitle="Cohort Sections &amp; Years"
            icon={<Users className="w-4 h-4 text-amber-600 dark:text-amber-400" />}
            active={activeTab === 'sections'}
            onClick={() => setActiveTab('sections')}
          />
          <TabButton
            title="Curriculum Assignments"
            subtitle="Course demand &amp; faculty links"
            icon={<Layers className="w-4 h-4 text-cyan-700 dark:text-cyan-300" />}
            active={activeTab === 'assignments'}
            onClick={() => setActiveTab('assignments')}
          />
          </>}
          {workspace === 'institution' && <nav className="it-section-tabs col-span-full mb-0" aria-label="Institution and tools sections"><button type="button" aria-pressed={activeTab === 'institution'} onClick={() => setActiveTab('institution')}><Clock3 aria-hidden="true" />Institution &amp; Time</button><button type="button" aria-pressed={activeTab === 'imports'} onClick={() => setActiveTab('imports')}><FileSpreadsheet aria-hidden="true" />Import &amp; Export</button></nav>}
        </div>
      </div>


      {/* TAB 1: COMPREHENSIVE FACULTY MASTER PROFILER HUB */}
      {workspace !== 'institution' && <MasterDataReadiness />}
      <p className={workspace === 'institution' ? 'it-scope-note' : 'text-sm text-slate-600 dark:text-slate-300'}>{workspace === 'institution' ? 'Institutional records are shared across timetable versions.' : 'Master records are shared across timetable versions. The version selector changes workload and schedule metrics; edits are global. Review a record’s change impact before modifying published data.'}</p>
      {activeTab === 'faculty' && (
        <div className="space-y-6">
          <FacultyMasterProfile
            facultyList={facultyList}
            subjectList={subjectList}
            sectionList={sectionList}
            activeVersionId={selectedVersionId ?? undefined}
            activeVersionLabel={activeVersionLabel}
            initialSearch={urlSearch && activeTab === 'faculty' ? urlSearch : undefined}
            loading={loading}
            loadError={facultyLoadError}
            onRetryLoad={() => void fetchData(selectedVersionId)}
            onAddFaculty={async (newFac) => {
              try {
                const res = await timetableApi.createFaculty(newFac);
                const created = res.data;
                if (!created || !Number.isInteger(created.id)) {
                  throw new Error('The server did not return the saved faculty record. Reload the faculty list before continuing.');
                }
                setFacultyList((prev) => [...prev, created]);
                showToast("Faculty profile created successfully!", "success");
              } catch (e: unknown) {
                const msg = getApiErrorMessage(e, "Failed to create faculty profile");
                showToast(msg, "error");
                throw e;
              }
            }}
            onUpdateFaculty={async (id, updatedFac) => {
              try {
                const res = await timetableApi.updateFaculty(id, { ...updatedFac, expected_updated_at: facultyList.find((item) => item.id === id)?.updated_at });
                const updated = res.data;
                if (!updated || updated.id !== id) throw new Error('The server did not return the saved faculty record. Reload the faculty list before continuing.');
                setFacultyList((prev) => prev.map((f) => (f.id === id ? ({ ...f, ...updated } as Faculty) : f)));
                showToast("Faculty master profile updated!", "success");
              } catch (e: unknown) {
                const msg = getApiErrorMessage(e, "Failed to update faculty profile");
                showToast(msg, "error");
                throw e;
              }
            }}
            onDeleteFaculty={async (id) => {
              try {
                await timetableApi.deleteFaculty(id);
                setFacultyList((prev) => prev.filter((f) => f.id !== id));
                showToast("Faculty record removed.", "info");
              } catch (e: unknown) {
                const msg = getApiErrorMessage(e, "Failed to delete faculty record");
                showToast(msg, "error");
                throw e;
              }
            }}
          />
        </div>
      )}


      {/* TAB 2: COMPREHENSIVE VENUE MASTER PROFILER HUB */}
      {activeTab === 'rooms' && (
        <div className="space-y-6">
          <VenueMasterProfile
            roomList={roomList}
            activeVersionId={selectedVersionId ?? undefined}
            activeVersionLabel={activeVersionLabel}
            initialSearch={urlSearch && activeTab === 'rooms' ? urlSearch : undefined}
            loading={loading}
            loadError={roomLoadError}
            onRetryLoad={() => void fetchData(selectedVersionId)}
            onAddRoom={async (newRoom) => {
              try {
                const res = await timetableApi.createRoom(newRoom);
                const created = res.data;
                if (!created || !Number.isInteger(created.id)) throw new Error('The server did not return the saved venue record. Reload the venue list before continuing.');
                setRoomList((prev) => [...prev, created]);
                showToast("New venue created successfully!", "success");
              } catch (e: unknown) {
                const msg = getApiErrorMessage(e, "Failed to create venue");
                showToast(msg, "error");
                throw new Error(msg);
              }
            }}
            onUpdateRoom={async (id, updatedRoom) => {
              try {
                const res = await timetableApi.updateRoom(id, { ...updatedRoom, expected_updated_at: roomList.find((item) => item.id === id)?.updated_at });
                const updated = res.data;
                if (!updated || updated.id !== id) throw new Error('The server did not return the saved venue record. Reload the venue list before continuing.');
                setRoomList((prev) => prev.map((r) => (r.id === id ? ({ ...r, ...updated } as Room) : r)));
                showToast("Venue specifications updated!", "success");
              } catch (e: unknown) {
                const msg = getApiErrorMessage(e, "Failed to update venue specifications");
                showToast(msg, "error");
                throw new Error(msg);
              }
            }}
            onDeleteRoom={async (id) => {
              try {
                await timetableApi.deleteRoom(id);
                setRoomList((prev) => prev.filter((r) => r.id !== id));
                showToast("Venue removed.", "info");
              } catch (e: unknown) {
                const msg = getApiErrorMessage(e, "Failed to delete venue");
                showToast(msg, "error");
                throw new Error(msg);
              }
            }}
            onExportRooms={async () => {
              try {
                const response = await timetableApi.exportRoomUtilization(selectedVersionId ?? undefined);
                const blob = response.data instanceof Blob ? response.data : new Blob([response.data]);
                const url = URL.createObjectURL(blob);
                const anchor = document.createElement('a');
                anchor.href = url;
                anchor.download = `venue-utilization-${selectedVersionId || 'active'}.xlsx`;
                document.body.appendChild(anchor);
                anchor.click();
                anchor.remove();
                URL.revokeObjectURL(url);
                showToast('Venue utilization export downloaded.', 'success');
              } catch (e: unknown) {
                const msg = getApiErrorMessage(e, 'Failed to export venue utilization');
                showToast(msg, 'error');
                throw new Error(msg);
              }
            }}
          />
        </div>
      )}


      {/* TAB 3: COMPREHENSIVE CURRICULUM MASTER PROFILER HUB */}
      {activeTab === 'subjects' && (
        loading ? (
          <MasterDataLoadState message="Loading curriculum courses…" />
        ) : subjectLoadError ? (
          <MasterDataLoadState error={subjectLoadError} onRetry={() => void fetchData(selectedVersionId)} />
        ) : <CurriculumMasterProfile
          subjectList={subjectList}
          activeVersionId={selectedVersionId ?? undefined}
          activeVersionLabel={activeVersionLabel}
          initialSearch={urlSearch && activeTab === 'subjects' ? urlSearch : undefined}
          onAddSubject={async (newSub) => {
            try {
              const res = await timetableApi.createSubject(newSub);
              const created = res.data;
              if (!created || !Number.isInteger(created.id)) {
                throw new Error('The server did not return the saved course record. Reload the course list before continuing.');
              }
              setSubjectList((prev) => [...prev, created]);
              showToast("New subject curriculum created successfully!", "success");
            } catch (e: unknown) {
              const msg = getApiErrorMessage(e, "Failed to create subject curriculum");
              showToast(msg, "error");
              throw e;
            }
          }}
          onUpdateSubject={async (id, updatedSub) => {
            try {
              const res = await timetableApi.updateSubject(id, { ...updatedSub, expected_updated_at: subjectList.find((item) => item.id === id)?.updated_at });
              const updated = res.data;
              if (!updated || updated.id !== id) throw new Error('The server did not return the saved course record. Reload the course list before continuing.');
              setSubjectList((prev) => prev.map((s) => (s.id === id ? ({ ...s, ...updated } as Subject) : s)));
              showToast("Subject curriculum updated!", "success");
            } catch (e: unknown) {
              const msg = getApiErrorMessage(e, "Failed to update subject curriculum");
              showToast(msg, "error");
              throw e;
            }
          }}
          onDeleteSubject={async (id) => {
            try {
              await timetableApi.deleteSubject(id);
              setSubjectList((prev) => prev.filter((s) => s.id !== id));
              showToast("Subject course removed.", "info");
            } catch (e: unknown) {
              const msg = getApiErrorMessage(e, "Failed to delete subject curriculum");
              showToast(msg, "error");
              throw e;
            }
          }}
        />
      )}

      {/* TAB 4: STUDENT SECTIONS COHORT MANAGER */}
      {activeTab === 'sections' && (
        loading ? (
          <MasterDataLoadState message="Loading student sections…" />
        ) : sectionLoadError ? (
          <MasterDataLoadState error={sectionLoadError} onRetry={() => void fetchData(selectedVersionId)} />
        ) : <SectionMasterProfile
          sectionList={sectionList}
          activeVersionId={selectedVersionId ?? undefined}
          activeVersionLabel={activeVersionLabel}
          initialSearch={urlSearch && activeTab === 'sections' ? urlSearch : undefined}
          onAddSection={async (newSec) => {
            try {
              const res = await timetableApi.createSection(newSec);
              const created = res.data;
              if (!created || !Number.isInteger(created.id)) {
                throw new Error('The server did not return the saved section record. Reload the section list before continuing.');
              }
              setSectionList((prev) => [...prev, created]);
              setAssignmentFocusSectionId(created.id);
              setActiveTab('assignments', true);
              showToast("Section created. Continue by copying a matching curriculum template or adding courses.", "success");
            } catch (e: unknown) {
              const msg = getApiErrorMessage(e, "Failed to register section cohort");
              showToast(msg, "error");
              throw e;
            }
          }}
          onUpdateSection={async (id, updatedSec) => {
            try {
              const res = await timetableApi.updateSection(id, { ...updatedSec, expected_updated_at: sectionList.find((item) => item.id === id)?.updated_at });
              const updated = res.data;
              if (!updated || updated.id !== id) throw new Error('The server did not return the saved section record. Reload the section list before continuing.');
              setSectionList((prev) => prev.map((s) => (s.id === id ? ({ ...s, ...updated } as Section) : s)));
              showToast("Section specifications updated!", "success");
            } catch (e: unknown) {
              const msg = getApiErrorMessage(e, "Failed to update section specifications");
              showToast(msg, "error");
              throw e;
            }
          }}
          onDeleteSection={async (id) => {
            try {
              await timetableApi.deleteSection(id);
              setSectionList((prev) => prev.filter((s) => s.id !== id));
              showToast("Section cohort removed.", "info");
            } catch (e: unknown) {
              const msg = getApiErrorMessage(e, "Failed to delete section cohort");
              showToast(msg, "error");
              throw e;
            }
          }}
        />
      )}

      {activeTab === 'assignments' && (
        loading ? (
          <MasterDataLoadState message="Loading sections, courses, and faculty for curriculum assignments…" />
        ) : sectionLoadError || subjectLoadError || facultyLoadError ? (
          <MasterDataLoadState
            error={sectionLoadError || subjectLoadError || facultyLoadError || 'Unable to load assignment reference data.'}
            onRetry={() => void fetchData(selectedVersionId)}
          />
        ) : (
          <SectionSubjectAssignmentManager
            sectionList={sectionList}
            facultyList={facultyList}
            subjectList={subjectList}
            initialSectionId={urlSectionId && Number.isInteger(Number(urlSectionId)) ? Number(urlSectionId) : assignmentFocusSectionId}
          />
        )
      )}

      {activeTab === 'institution' && (
        loading ? (
          <MasterDataLoadState message="Loading reference entities…" />
        ) : facultyLoadError || roomLoadError || sectionLoadError || subjectLoadError ? (
          <MasterDataLoadState error={facultyLoadError || roomLoadError || sectionLoadError || subjectLoadError || 'Unable to load institutional reference data.'} onRetry={() => void fetchData(selectedVersionId)} />
        ) : (
          <InstitutionalConfigurationManager
            subjectList={subjectList}
            facultyList={facultyList}
            roomList={roomList}
            sectionList={sectionList}
          />
        )
      )}

      {activeTab === 'imports' && <BulkMasterDataTools />}
      {workspace === 'institution' && <details className="it-readiness"><summary>Data readiness checks</summary><MasterDataReadiness /></details>}

    </div>
  );
}

function MasterDataLoadState({
  message,
  error,
  onRetry,
}: {
  message?: string;
  error?: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role={error ? 'alert' : 'status'}
      aria-live="polite"
      className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 px-4 py-3 text-sm text-slate-700 dark:text-slate-200"
    >
      <p>{error || message}</p>
      {error && onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex min-h-10 items-center justify-center rounded-lg border border-slate-300 dark:border-slate-700 px-3 font-semibold hover:bg-slate-50 dark:hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
        >
          Retry loading
        </button>
      )}
    </div>
  );
}

function TabButton({
  title,
  count,
  subtitle,
  icon,
  active,
  onClick,
}: {
  title: string;
  count?: number;
  subtitle: string;
  icon: React.ReactNode;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`group px-3 py-2 rounded-xl border text-left transition-all duration-200 cursor-pointer flex items-center gap-2.5 relative overflow-hidden ${
        active
          ? 'bg-blue-50/70 dark:bg-blue-950/60 border-blue-500/80 dark:border-blue-500 shadow-xs ring-1 ring-blue-500/30'
          : 'bg-slate-50/70 dark:bg-slate-800/50 border-slate-200/80 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700 hover:bg-slate-100/80'
      }`}
    >
      <div className={`p-1.5 rounded-lg transition-colors shrink-0 ${
        active ? 'bg-white dark:bg-blue-900/60 shadow-xs' : 'bg-white dark:bg-slate-800'
      }`}>
        {icon}
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <h3 className={`font-bold text-xs truncate ${active ? 'text-blue-950 dark:text-blue-100' : 'text-slate-800 dark:text-slate-200'}`}>
            {title}
          </h3>
          {count !== undefined && <span className={`text-[10px] font-mono px-1.5 py-0.2 rounded-full font-bold shrink-0 ${
            active ? 'bg-blue-200/80 dark:bg-blue-900 text-blue-800 dark:text-blue-200' : 'bg-slate-200/70 dark:bg-slate-700 text-slate-600 dark:text-slate-300'
          }`}>
            {count}
          </span>}
        </div>
        <p className="text-[10px] text-slate-500 dark:text-slate-400 font-medium truncate">{subtitle}</p>
      </div>
    </button>
  );
}

