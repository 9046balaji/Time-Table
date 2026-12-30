'use client';

import { formatApiError } from '@/lib/api-errors';
import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import { useSearchParams } from 'next/navigation';
import {
  Users,
  GraduationCap,
  Building2,
  BookOpen,
  Search,
  X,
  Shield,
  Layers,
  FileSpreadsheet,
  Clock3,
} from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { AUTH_STATE_EVENT } from '@/lib/auth';
import { clearActiveVersion, getSavedEnum, getSavedState, resolvePreferredVersion, saveActiveVersion, saveState } from '@/lib/persistence';
import { sortVersionsByOrder, pickDefaultVersion, formatVersionStatusTag } from '@/lib/versionSort';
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

type TabType = 'faculty' | 'rooms' | 'subjects' | 'sections' | 'assignments' | 'institution' | 'imports' | 'readiness';

const CONFIGURE_TABS: readonly TabType[] = ['faculty', 'rooms', 'subjects', 'sections', 'assignments', 'institution', 'imports', 'readiness'];

function getApiErrorMessage(error: unknown, fallback: string): string {
  return formatApiError(error, fallback);
}

export default function ConfigurePage() {
  const searchParams = useSearchParams();
  const urlTab = searchParams?.get('tab');
  const urlSearch = searchParams?.get('search');
  const urlVersionId = searchParams?.get('version_id');
  const urlSectionId = searchParams?.get('section_id');
  const urlCourseId = searchParams?.get('course_id');
  const urlEntityId = searchParams?.get('entity_id');
  const urlEntityType = searchParams?.get('entity_type');
  const parsedEntityId = urlEntityId && Number.isInteger(Number(urlEntityId)) ? Number(urlEntityId) : null;
  const previousUrlTab = useRef(urlTab);
  const [tabHydrated, setTabHydrated] = useState(false);

  const [activeTab, setActiveTabState] = useState<TabType>('faculty');
  const workspace = activeTab === 'faculty' || activeTab === 'rooms' ? 'people' : activeTab === 'subjects' || activeTab === 'sections' || activeTab === 'assignments' || activeTab === 'readiness' ? 'curriculum' : 'institution';

  // Timetable Version State
  const [versions, setVersions] = useState<TimetableVersionInfo[]>([]);
  const [versionsLoadError, setVersionsLoadError] = useState<string | null>(null);
  const [versionsRetryKey, setVersionsRetryKey] = useState(0);
  const [selectedVersionId, setSelectedVersionId] = useState<number | null>(() => urlVersionId ? Number(urlVersionId) : null);
  const [sessionRefreshKey, setSessionRefreshKey] = useState(0);
  const versionsRequestGeneration = useRef(0);
  const masterDataRequestGeneration = useRef(0);
  const [versionSearchQuery, setVersionSearchQuery] = useState('');
  const activeScheduleVersion = versions.find((version) => Boolean(version.is_current || version.is_active));
  const selectedMetricsVersion = versions.find((version) => version.id === selectedVersionId);

  useEffect(() => {
    const refreshForSessionChange = () => {
      // Invalidate in-flight old-tenant requests synchronously, before React
      // schedules the new effects that fetch the switched tenant's records.
      versionsRequestGeneration.current += 1;
      masterDataRequestGeneration.current += 1;
      clearActiveVersion();
      setVersions([]);
      setVersionsLoadError(null);
      setSelectedVersionId(null);
      setSessionRefreshKey((current) => current + 1);
    };
    window.addEventListener(AUTH_STATE_EVENT, refreshForSessionChange);
    return () => window.removeEventListener(AUTH_STATE_EVENT, refreshForSessionChange);
  }, []);

  const setActiveTab = (tab: TabType, afterCommittedSave = false) => {
    if (!afterCommittedSave && tab !== activeTab && !confirmDiscardMasterChanges()) return;
    setActiveTabState(tab);
    saveState('vfstr_configure_tab', tab, 'tab');
  };

  // Explicit deep links (?tab=...) take precedence; otherwise restore the last persisted tab.
  useEffect(() => {
    if (urlTab && (CONFIGURE_TABS as readonly string[]).includes(urlTab)) {
      setActiveTabState(urlTab as TabType);
      saveState('vfstr_configure_tab', urlTab, 'tab');
    } else if (!tabHydrated) {
      const savedTab = getSavedEnum<TabType>('vfstr_configure_tab', CONFIGURE_TABS, 'faculty');
      setActiveTabState(savedTab);
      if (savedTab !== 'faculty') {
        saveState('vfstr_configure_tab', savedTab, 'tab');
      }
    } else if (previousUrlTab.current && !urlTab) {
      const savedTab = getSavedEnum<TabType>('vfstr_configure_tab', CONFIGURE_TABS, 'faculty');
      setActiveTabState(savedTab);
    }
    previousUrlTab.current = urlTab;
    if (!tabHydrated) {
      setVersionSearchQuery(getSavedState('vfstr_configure_version_search', undefined, ''));
      setTabHydrated(true);
    }
  }, [urlTab, tabHydrated]);

  useEffect(() => {
    if (!tabHydrated) return;
    saveState('vfstr_configure_version_search', versionSearchQuery);
  }, [versionSearchQuery, tabHydrated]);

  // Fetch Versions
  useEffect(() => {
    const requestGeneration = ++versionsRequestGeneration.current;
    timetableApi.getVersions()
      .then((res) => {
        if (requestGeneration !== versionsRequestGeneration.current) return;
        if (!Array.isArray(res.data)) throw new Error('The timetable versions response has an unexpected format.');
        const vList = Array.isArray(res.data) && res.data.length > 0 ? res.data : [];
        if (!vList.length) {
          setVersions([]);
          setSelectedVersionId(null);
          clearActiveVersion();
          setVersionsLoadError(null);
          return;
        }
        const sorted = sortVersionsByOrder(vList);
        setVersions(sorted);
        const preferred = resolvePreferredVersion(sorted, urlVersionId, pickDefaultVersion);
        if (preferred) {
          setSelectedVersionId(preferred.id);
          saveActiveVersion(
            preferred.id,
            'version_id',
            preferred.version_label || `Version ${preferred.id}`,
            preferred.created_at_ist || undefined,
          );
        }
        setVersionsLoadError(null);
      })
      .catch((loadError: unknown) => {
        if (requestGeneration === versionsRequestGeneration.current) {
          setVersions([]);
          setSelectedVersionId(null);
          clearActiveVersion();
          setVersionsLoadError(getApiErrorMessage(loadError, 'Timetable versions could not be loaded. Check access or connectivity, then retry.'));
        }
      });
  }, [urlVersionId, sessionRefreshKey, versionsRetryKey]);

  const selectedVersion = useMemo(() => {
    if (!versions.length) return null;
    return versions.find((v) => v.id === selectedVersionId) || versions.find((v) => v.is_current || v.is_active) || versions[0];
  }, [versions, selectedVersionId]);

  const activeVersionLabel = selectedVersion
    ? (selectedVersion.version_label ? `${selectedVersion.version_label}` : `Version ${selectedVersion.id}`)
    : (selectedVersionId ? `Version ${selectedVersionId}` : undefined);
  const pageTitle = activeTab === 'faculty' ? 'Faculty Instructors'
    : activeTab === 'rooms' ? 'Venues & Labs'
      : activeTab === 'subjects' ? 'Curriculum Courses'
        : activeTab === 'sections' ? 'Student Sections'
          : activeTab === 'assignments' ? 'Teaching Assignments'
            : activeTab === 'readiness' ? 'Master Data Readiness' : 'Institution & Tools';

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

  const selectMetricsVersion = (versionId: number) => {
    const version = versions.find((item) => item.id === versionId);
    if (!version) return;
    setSelectedVersionId(version.id);
    saveActiveVersion(version.id, 'version_id', version.version_label || `Version ${version.id}`, version.created_at_ist || undefined);
    showToast(`Metrics now use ${version.version_label || `Version ${version.id}`}. Master records remain shared across versions.`, 'info');
  };

  // Fetch master data for the chosen version
  const fetchData = useCallback(async (vId?: number | null) => {
    const requestGeneration = ++masterDataRequestGeneration.current;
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

      if (requestGeneration !== masterDataRequestGeneration.current) return;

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
      if (requestGeneration !== masterDataRequestGeneration.current) return;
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
      if (requestGeneration === masterDataRequestGeneration.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData(selectedVersionId);
  }, [fetchData, selectedVersionId, sessionRefreshKey]);

  const facultyCountLabel = loading ? '…' : facultyLoadError ? '—' : String(facultyList.length);
  const venueCountLabel = loading ? '…' : roomLoadError ? '—' : String(roomList.length);
  const leadMetricsVersion = selectedMetricsVersion || activeScheduleVersion || pickDefaultVersion(versions);
  const historicalMetricsVersions = leadMetricsVersion ? versions.filter((version) => version.id !== leadMetricsVersion.id) : versions;
  const filteredHistoricalMetricsVersions = historicalMetricsVersions.filter((version) => {
    const query = versionSearchQuery.trim().toLocaleLowerCase();
    if (!query) return true;
    return [version.version_label, String(version.id), version.created_at_ist, version.created_at]
      .some((value) => value?.toLocaleLowerCase().includes(query));
  });

  return (
    <div className="master-data-work-surface space-y-2.5 w-full max-w-full pb-8">
      {versionsLoadError && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-100">
          <span>{versionsLoadError}</span>
          <button type="button" onClick={() => setVersionsRetryKey((current) => current + 1)} className="min-h-8 rounded-lg border border-amber-400 px-3 py-1 text-xs font-semibold hover:bg-amber-100 dark:border-amber-700 dark:hover:bg-amber-900/50">Retry loading schedules</button>
        </div>
      )}
      {/* Unified Master Data Control Card (Header + Entity Navigation Tabs) */}
      <div className="bg-white dark:bg-[#0f1011] px-4 pt-3.5 pb-0 sm:px-5 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none space-y-2.5 overflow-hidden">
        {/* Top Header Row */}
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <h1 className="text-base sm:text-lg font-bold text-[#0d253d] dark:text-[#f7f8f8] tracking-tight text-balance">{pageTitle}</h1>
            <p className="text-xs text-[#475569] dark:text-[#8a8f98]">
              {activeTab === 'assignments' ? 'Link courses and instructors to student sections.' : activeTab === 'imports' ? 'Import, export and update master records.' : activeTab === 'readiness' ? 'Review cross-section checks before timetable generation.' : workspace === 'institution' ? 'Shared academic structure and teaching rules.' : selectedMetricsVersion && activeScheduleVersion && selectedMetricsVersion.id !== activeScheduleVersion.id ? `Shared masters · metrics ${selectedMetricsVersion.version_label || `V${selectedMetricsVersion.id}`} · active ${activeScheduleVersion.version_label || `V${activeScheduleVersion.id}`}.` : `Shared master data · workload metrics from active ${activeScheduleVersion?.version_label || 'schedule'}.`}
            </p>
          </div>

          <div className="flex min-w-0 flex-wrap items-center gap-2">
            {/* Timetable Version Switcher */}
            {workspace !== 'institution' && activeTab !== 'assignments' && activeTab !== 'readiness' && versions.length > 0 && (
              <>
                {historicalMetricsVersions.length > 8 && <label className="flex min-h-8 min-w-0 items-center gap-1.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#141516] px-2.5 text-[11px] font-semibold text-[#475569] dark:text-[#8a8f98] focus-within:ring-2 focus-within:ring-[#533afd]">
                  <Search aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
                  <span className="whitespace-nowrap">History</span>
                  <span className="sr-only">Search historical schedules by name, version number, or date</span>
                  <input
                    type="search"
                    value={versionSearchQuery}
                    onChange={(event) => setVersionSearchQuery(event.target.value)}
                    placeholder="Version or date…"
                    aria-label="Search historical schedules by name, version number, or date"
                    className="w-28 min-w-0 bg-transparent text-xs font-medium text-[#0d253d] dark:text-[#f7f8f8] placeholder:text-[#475569] dark:placeholder:text-[#8a8f98] focus-visible:outline-none sm:w-32"
                  />
                  {versionSearchQuery && <button type="button" onClick={() => setVersionSearchQuery('')} aria-label="Clear schedule search" className="rounded p-1 text-[#475569] dark:text-[#8a8f98] hover:bg-[#f6f9fc] dark:hover:bg-[#18191a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"><X aria-hidden="true" className="h-3 w-3" /></button>}
                </label>}
                <label className="flex min-w-0 max-w-full items-center gap-1.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] px-2.5 py-1 text-[10px] font-semibold text-[#475569] dark:text-[#8a8f98]">
                  <span>Metrics</span>
                  <select
                    value={selectedVersionId || ''}
                    onChange={(e) => selectMetricsVersion(Number(e.target.value))}
                    aria-label="Timetable metrics version"
                    className="min-w-0 max-w-[13rem] bg-transparent text-xs font-semibold text-[#533afd] dark:text-indigo-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer pr-1"
                  >
                    {leadMetricsVersion && <optgroup label={leadMetricsVersion.is_current || leadMetricsVersion.is_active ? 'Active schedule' : 'Selected/default schedule'}><option value={leadMetricsVersion.id} className="bg-white dark:bg-[#0f1011] text-[#0d253d] dark:text-[#f7f8f8]">{leadMetricsVersion.version_label || `Version ${leadMetricsVersion.id}`}{leadMetricsVersion.is_current || leadMetricsVersion.is_active ? ' · Active' : ' · Selected'}</option></optgroup>}
                    {historicalMetricsVersions.length > 0 && <optgroup label={`Historical schedules (${filteredHistoricalMetricsVersions.length} of ${historicalMetricsVersions.length})`}>
                      {filteredHistoricalMetricsVersions.map((version) => <option key={version.id} value={version.id} className="bg-white dark:bg-[#0f1011] text-[#0d253d] dark:text-[#f7f8f8]">{version.version_label || `Version ${version.id}`}{formatVersionStatusTag(version)}</option>)}
                    </optgroup>}
                  </select>
                </label>
                {activeScheduleVersion && selectedMetricsVersion?.id !== activeScheduleVersion.id && <button type="button" onClick={() => selectMetricsVersion(activeScheduleVersion.id)} className="it-button min-h-8 px-2.5 py-1 text-xs">Use active {activeScheduleVersion.version_label || `V${activeScheduleVersion.id}`}</button>}
                {versionSearchQuery.trim() && filteredHistoricalMetricsVersions.length === 0 && <span role="status" className="sr-only">No historical schedules match this search.</span>}
              </>
            )}
          </div>
        </div>

        <nav aria-label="Master data workspaces" className="flex flex-wrap gap-1.5 border-t border-[#e3e8ee] dark:border-[#23252a] pt-2.5">
          {([{ id: 'people', label: 'People & Places', tab: 'faculty' }, { id: 'curriculum', label: 'Academic Setup', tab: 'subjects' }, { id: 'institution', label: 'Institution & Tools', tab: 'institution' }] as const).map((item) => <button key={item.id} type="button" aria-pressed={workspace === item.id} onClick={() => setActiveTab(item.tab)} className={`min-h-9 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer ${workspace === item.id ? 'bg-[#533afd] text-white shadow-sm' : 'text-[#475569] dark:text-[#8a8f98] hover:bg-[#f6f9fc] dark:hover:bg-[#141516] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]'}`}>{item.label}</button>)}
        </nav>
        <div className="pt-0.5">
          {workspace === 'people' && <nav className="it-section-tabs col-span-full mb-0" aria-label="People and places sections"><button type="button" aria-label={`Faculty Instructors (${facultyCountLabel})`} aria-pressed={activeTab === 'faculty'} onClick={() => setActiveTab('faculty')}><GraduationCap aria-hidden="true" />Faculty <span className="it-badge">{facultyCountLabel}</span></button><button type="button" aria-label={`Venues and Labs (${venueCountLabel})`} aria-pressed={activeTab === 'rooms'} onClick={() => setActiveTab('rooms')}><Building2 aria-hidden="true" />Venues <span className="it-badge">{venueCountLabel}</span></button></nav>}
          {workspace === 'curriculum' && <nav className="it-section-tabs ca-subnav col-span-full mb-0" aria-label="Academic setup sections"><button type="button" aria-label="Curriculum Courses" aria-pressed={activeTab === 'subjects'} onClick={() => setActiveTab('subjects')}><BookOpen aria-hidden="true" />Courses</button><button type="button" aria-label="Student Sections" aria-pressed={activeTab === 'sections'} onClick={() => setActiveTab('sections')}><Users aria-hidden="true" />Sections</button><button type="button" aria-label="Teaching Assignments" aria-pressed={activeTab === 'assignments'} onClick={() => setActiveTab('assignments')}><Layers aria-hidden="true" />Teaching Assignments</button><button type="button" aria-pressed={activeTab === 'readiness'} onClick={() => setActiveTab('readiness')}><Shield aria-hidden="true" />Data readiness</button></nav>}
          {workspace === 'institution' && <nav className="it-section-tabs col-span-full mb-0" aria-label="Institution and tools sections"><button type="button" aria-pressed={activeTab === 'institution'} onClick={() => setActiveTab('institution')}><Clock3 aria-hidden="true" />Institution &amp; Time</button><button type="button" aria-pressed={activeTab === 'imports'} onClick={() => setActiveTab('imports')}><FileSpreadsheet aria-hidden="true" />Import &amp; Export</button></nav>}
        </div>
      </div>


      {/* Primary record lists appear before secondary readiness diagnostics. */}
      {activeTab === 'faculty' && (
        <div className="space-y-4">
          <FacultyMasterProfile
            facultyList={facultyList}
            subjectList={subjectList}
            sectionList={sectionList}
            activeVersionId={selectedVersionId ?? undefined}
            activeVersionLabel={activeVersionLabel}
            initialSearch={urlSearch && activeTab === 'faculty' ? urlSearch : undefined}
            initialFacultyId={parsedEntityId}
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
        <div className="space-y-4">
          <VenueMasterProfile
            roomList={roomList}
            activeVersionId={selectedVersionId ?? undefined}
            activeVersionLabel={activeVersionLabel}
            initialSearch={urlSearch && activeTab === 'rooms' ? urlSearch : undefined}
            initialVenueId={parsedEntityId}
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
          initialSubjectId={parsedEntityId}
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
          initialSectionId={parsedEntityId}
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
            initialCourseId={urlCourseId && Number.isInteger(Number(urlCourseId)) ? Number(urlCourseId) : null}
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
            key={sessionRefreshKey}
            subjectList={subjectList}
            facultyList={facultyList}
            roomList={roomList}
            sectionList={sectionList}
            initialCohortId={urlEntityType === 'combined_cohort' ? parsedEntityId : null}
          />
        )
      )}

      {activeTab === 'imports' && <BulkMasterDataTools />}
      {activeTab === 'readiness' && <MasterDataReadiness sectionList={sectionList} />}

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
      className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-4 py-3 text-sm text-[#0d253d] dark:text-[#f7f8f8]"
    >
      <p>{error || message}</p>
      {error && onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex min-h-10 items-center justify-center rounded-lg border border-[#e3e8ee] dark:border-[#23252a] px-3 font-semibold hover:bg-[#f6f9fc] dark:hover:bg-[#141516] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer transition-colors motion-reduce:transition-none"
        >
          Retry loading
        </button>
      )}
    </div>
  );
}

