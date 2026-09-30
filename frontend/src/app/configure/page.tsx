'use client';

import React, { useState, useEffect, useMemo, useCallback } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import {
  Users, GraduationCap, Building2, BookOpen, Plus, Search, Filter,
  Upload, Download, CheckCircle2, AlertCircle, Edit, Trash2, X, Sparkles,
  Bot, Sliders, Shield, Layers, FileSpreadsheet, Check, Info
} from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { getSavedState, saveState } from '@/lib/persistence';
import { Faculty, Room, Subject, Section } from '@/lib/types';
import { FacultyMasterProfile } from '@/components/faculty/FacultyMasterProfile';
import { VenueMasterProfile } from '@/components/rooms/VenueMasterProfile';
import { CurriculumMasterProfile } from '@/components/subjects/CurriculumMasterProfile';
import { SectionMasterProfile } from '@/components/sections/SectionMasterProfile';
import { BuildingBlockChart } from '@/components/analytics/BuildingBlockChart';


type TabType = 'faculty' | 'rooms' | 'subjects' | 'sections';


interface ToastState {
  type: 'success' | 'error' | 'info';
  message: string;
}

export default function ConfigurePage() {
  const searchParams = useSearchParams();
  const urlTab = searchParams?.get('tab');
  const urlSearch = searchParams?.get('search');

  const [activeTab, setActiveTabState] = useState<TabType>('faculty');
  const [toast, setToast] = useState<ToastState | null>(null);

  const setActiveTab = (tab: TabType) => {
    setActiveTabState(tab);
    saveState('vfstr_configure_tab', tab, 'tab');
  };

  // Restore saved active tab from URL query param or localStorage
  useEffect(() => {
    const saved = getSavedState('vfstr_configure_tab', 'tab', '');
    if (saved && ['faculty', 'rooms', 'subjects', 'sections'].includes(saved)) {
      setActiveTabState(saved as TabType);
    }
  }, []);

  // Sync active tab with URL query param if present
  useEffect(() => {
    if (urlTab && ['faculty', 'rooms', 'subjects', 'sections'].includes(urlTab)) {
      setActiveTabState(urlTab as TabType);
      saveState('vfstr_configure_tab', urlTab, 'tab');
    }
  }, [urlTab]);

  // Entity States
  const [facultyList, setFacultyList] = useState<Faculty[]>([]);
  const [roomList, setRoomList] = useState<Room[]>([]);
  const [subjectList, setSubjectList] = useState<Subject[]>([]);
  const [sectionList, setSectionList] = useState<Section[]>([]);
  const [loading, setLoading] = useState(true);

  // Section Tab Pagination & Search State
  const [sectionSearch, setSectionSearch] = useState("");
  const [sectionPage, setSectionPage] = useState(1);
  const sectionsPerPage = 10;

  // Sync search with section search if on sections tab
  useEffect(() => {
    if (urlSearch && urlTab === 'sections') {
      setSectionSearch(decodeURIComponent(urlSearch));
    }
  }, [urlSearch, urlTab]);

  // Collapsible Analytics State
  const [showRoomAnalytics, setShowRoomAnalytics] = useState(false);

  const filteredSections = useMemo(() => {
    return sectionList.filter((s: Section) =>
      s.name.toLowerCase().includes(sectionSearch.toLowerCase())
    );
  }, [sectionList, sectionSearch]);

  const paginatedSections = useMemo(() => {
    const start = (sectionPage - 1) * sectionsPerPage;
    return filteredSections.slice(start, start + sectionsPerPage);
  }, [filteredSections, sectionPage]);

  const totalSectionPages = Math.ceil(filteredSections.length / sectionsPerPage) || 1;



  const showToast = (message: string, type: 'success' | 'error' | 'info' = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  // Fetch initial master data
  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const [facRes, roomRes, subRes, secRes] = await Promise.all([
        timetableApi.getFaculty().catch(() => ({ data: [] })),
        timetableApi.getRooms().catch(() => ({ data: [] })),
        timetableApi.getSubjects().catch(() => ({ data: [] })),
        timetableApi.getSections().catch(() => ({ data: [] })),
      ]);

      const rawFacs = Array.isArray(facRes.data) ? facRes.data : (facRes.data as any)?.items || [];
      const rawRooms = Array.isArray(roomRes.data) ? roomRes.data : (roomRes.data as any)?.items || [];
      const rawSubjs = Array.isArray(subRes.data) ? subRes.data : (subRes.data as any)?.items || [];
      const rawSecs = Array.isArray(secRes.data) ? secRes.data : (secRes.data as any)?.items || [];

      // No hardcoded fallback data — use only what the DB returns
      setFacultyList(rawFacs);
      setRoomList(rawRooms);
      setSubjectList(rawSubjs);
      setSectionList(rawSecs);
    } catch (err) {
      console.error(err);
      showToast('Backend API is offline — no master data available. Please start the backend server.', 'error');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  return (
    <div className="space-y-4 w-full max-w-full pb-8">
      {/* Toast Notification Banner */}
      {toast && (
        <div className={`fixed top-4 right-4 z-50 flex items-center gap-2 px-4 py-3 rounded-xl shadow-xl border text-xs font-bold transition-all ${
          toast.type === 'error' ? 'bg-red-900 text-white border-red-700' :
          toast.type === 'info' ? 'bg-indigo-900 text-white border-indigo-700' :
          'bg-emerald-900 text-white border-emerald-700'
        }`}>
          <CheckCircle2 className="w-4 h-4 text-emerald-400" />
          <span>{toast.message}</span>
        </div>
      )}

      {/* Unified Master Data Control Card (Header + Entity Navigation Tabs) */}
      <div className="bg-white dark:bg-slate-900 p-3.5 sm:p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm space-y-3">
        {/* Top Header Row */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-base sm:text-lg font-black text-slate-900 dark:text-white tracking-tight">
                Master Data &amp; Entity Configuration
              </h1>
              <span className="inline-flex items-center gap-1.5 px-2 py-0.5 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 rounded-md text-[10px] font-bold border border-blue-100 dark:border-blue-800">
                ACSE Scope • AY 2026-27 Sem I
              </span>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Configure Faculty Workload Caps, Venues, Curriculum Credits, and Cohort Sections
            </p>
          </div>

          <Link
            href="/schedule"
            className="inline-flex items-center justify-center gap-1.5 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white px-3 py-1.5 rounded-xl font-bold text-xs shadow-sm transition-all cursor-pointer shrink-0"
          >
            <Bot className="w-3.5 h-3.5" /> Proceed to AI Solver Engine
          </Link>
        </div>

        {/* Integrated Entity Switcher Strip */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800/80">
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
        </div>
      </div>


      {/* TAB 1: COMPREHENSIVE FACULTY MASTER PROFILER HUB */}
      {activeTab === 'faculty' && (
        <div className="space-y-6">
          <FacultyMasterProfile
            facultyList={facultyList}
            subjectList={subjectList}
            sectionList={sectionList}
            initialSearch={urlSearch && activeTab === 'faculty' ? decodeURIComponent(urlSearch) : undefined}
            onAddFaculty={async (newFac) => {
              try {
                const res = await timetableApi.createFaculty(newFac);
                setFacultyList((prev) => [...prev, res.data || ({ ...newFac, id: Date.now() } as Faculty)]);
                showToast("Faculty profile created successfully!");
              } catch (e) {
                setFacultyList((prev) => [...prev, { ...newFac, id: Date.now() } as Faculty]);
                showToast("Faculty profile added!");
              }
            }}
            onUpdateFaculty={async (id, updatedFac) => {
              try {
                await timetableApi.updateFaculty(id, updatedFac);
                setFacultyList((prev) => prev.map((f) => (f.id === id ? ({ ...f, ...updatedFac } as Faculty) : f)));
                showToast("Faculty master profile updated!");
              } catch (e) {
                setFacultyList((prev) => prev.map((f) => (f.id === id ? ({ ...f, ...updatedFac } as Faculty) : f)));
                showToast("Faculty master profile updated!");
              }
            }}
            onDeleteFaculty={async (id) => {
              if (!confirm("Are you sure you want to remove this faculty member from master records?")) return;
              try {
                await timetableApi.deleteFaculty(id);
                setFacultyList((prev) => prev.filter((f) => f.id !== id));
                showToast("Faculty record removed.");
              } catch (e) {
                setFacultyList((prev) => prev.filter((f) => f.id !== id));
                showToast("Faculty record removed.");
              }
            }}
          />
        </div>
      )}


      {/* TAB 2: COMPREHENSIVE VENUE MASTER PROFILER HUB */}
      {activeTab === 'rooms' && (
        <div className="space-y-6">
          <div className="flex justify-end">
            <button
              onClick={() => setShowRoomAnalytics(!showRoomAnalytics)}
              className="text-xs font-bold text-emerald-700 dark:text-emerald-300 hover:underline inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 transition-colors cursor-pointer"
            >
              <Sliders className="w-3.5 h-3.5" />
              {showRoomAnalytics ? "Hide Building Capacity Analytics" : "Show Building Capacity Analytics"}
            </button>
          </div>
          {showRoomAnalytics && <BuildingBlockChart />}

          <VenueMasterProfile
            roomList={roomList}
            initialSearch={urlSearch && activeTab === 'rooms' ? decodeURIComponent(urlSearch) : undefined}
            onAddRoom={async (newRoom) => {
              try {
                const res = await timetableApi.createRoom(newRoom);
                setRoomList((prev) => [...prev, res.data || ({ ...newRoom, id: Date.now() } as Room)]);
                showToast("New venue created successfully!");
              } catch (e) {
                setRoomList((prev) => [...prev, { ...newRoom, id: Date.now() } as Room]);
                showToast("Venue added!");
              }
            }}
            onUpdateRoom={async (id, updatedRoom) => {
              try {
                await timetableApi.updateRoom(id, updatedRoom);
                setRoomList((prev) => prev.map((r) => (r.id === id ? ({ ...r, ...updatedRoom } as Room) : r)));
                showToast("Venue specifications updated!");
              } catch (e) {
                setRoomList((prev) => prev.map((r) => (r.id === id ? ({ ...r, ...updatedRoom } as Room) : r)));
                showToast("Venue updated!");
              }
            }}
            onDeleteRoom={async (id) => {
              if (!confirm("Are you sure you want to remove this venue from records?")) return;
              try {
                await timetableApi.deleteRoom(id);
                setRoomList((prev) => prev.filter((r) => r.id !== id));
                showToast("Venue removed.");
              } catch (e) {
                setRoomList((prev) => prev.filter((r) => r.id !== id));
                showToast("Venue removed.");
              }
            }}
          />
        </div>
      )}


      {/* TAB 3: COMPREHENSIVE CURRICULUM MASTER PROFILER HUB */}
      {activeTab === 'subjects' && (
        <CurriculumMasterProfile
          subjectList={subjectList}
          initialSearch={urlSearch && activeTab === 'subjects' ? decodeURIComponent(urlSearch) : undefined}
          onAddSubject={async (newSub) => {
            try {
              const res = await timetableApi.createSubject(newSub);
              setSubjectList((prev) => [...prev, res.data || ({ ...newSub, id: Date.now() } as Subject)]);
              showToast("New subject curriculum created successfully!");
            } catch (e) {
              setSubjectList((prev) => [...prev, { ...newSub, id: Date.now() } as Subject]);
              showToast("Subject course added!");
            }
          }}
          onUpdateSubject={async (id, updatedSub) => {
            try {
              await timetableApi.updateSubject(id, updatedSub);
              setSubjectList((prev) => prev.map((s) => (s.id === id ? ({ ...s, ...updatedSub } as Subject) : s)));
              showToast("Subject curriculum updated!");
            } catch (e) {
              setSubjectList((prev) => prev.map((s) => (s.id === id ? ({ ...s, ...updatedSub } as Subject) : s)));
              showToast("Subject course updated!");
            }
          }}
          onDeleteSubject={async (id) => {
            if (!confirm("Are you sure you want to remove this subject from curriculum?")) return;
            try {
              await timetableApi.deleteSubject(id);
              setSubjectList((prev) => prev.filter((s) => s.id !== id));
              showToast("Subject course removed.");
            } catch (e) {
              setSubjectList((prev) => prev.filter((s) => s.id !== id));
              showToast("Subject course removed.");
            }
          }}
        />
      )}

      {/* TAB 4: STUDENT SECTIONS COHORT MANAGER */}
      {activeTab === 'sections' && (
        <SectionMasterProfile
          sectionList={sectionList}
          initialSearch={urlSearch && activeTab === 'sections' ? decodeURIComponent(urlSearch) : undefined}
          onAddSection={async (newSec) => {
            try {
              const res = await timetableApi.createSection(newSec);
              setSectionList((prev) => [...prev, res.data || ({ ...newSec, id: Date.now() } as Section)]);
              showToast("New section cohort registered successfully!");
            } catch (e) {
              setSectionList((prev) => [...prev, { ...newSec, id: Date.now() } as Section]);
              showToast("Section cohort registered!");
            }
          }}
          onUpdateSection={async (id, updatedSec) => {
            try {
              await timetableApi.updateSection(id, updatedSec);
              setSectionList((prev) => prev.map((s) => (s.id === id ? ({ ...s, ...updatedSec } as Section) : s)));
              showToast("Section specifications updated!");
            } catch (e) {
              setSectionList((prev) => prev.map((s) => (s.id === id ? ({ ...s, ...updatedSec } as Section) : s)));
              showToast("Section specifications updated!");
            }
          }}
          onDeleteSection={async (id) => {
            if (!confirm("Are you sure you want to remove this section cohort?")) return;
            try {
              await timetableApi.deleteSection(id);
              setSectionList((prev) => prev.filter((s) => s.id !== id));
              showToast("Section cohort removed.");
            } catch (e) {
              setSectionList((prev) => prev.filter((s) => s.id !== id));
              showToast("Section cohort removed.");
            }
          }}
        />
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
  count: number;
  subtitle: string;
  icon: React.ReactNode;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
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
          <span className={`text-[10px] font-mono px-1.5 py-0.2 rounded-full font-bold shrink-0 ${
            active ? 'bg-blue-200/80 dark:bg-blue-900 text-blue-800 dark:text-blue-200' : 'bg-slate-200/70 dark:bg-slate-700 text-slate-600 dark:text-slate-300'
          }`}>
            {count}
          </span>
        </div>
        <p className="text-[10px] text-slate-500 dark:text-slate-400 font-medium truncate">{subtitle}</p>
      </div>
    </button>
  );
}

