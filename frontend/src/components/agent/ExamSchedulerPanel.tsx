'use client';

import React, { useState, useEffect, useMemo } from 'react';
import { 
  Calendar, ShieldCheck, CheckCircle2, Clock, Users, Building, Play, 
  Download, Search, Filter, BookOpen, UserCheck, Layers, Eye, RefreshCw, 
  ChevronRight, AlertCircle, Sparkles, ChevronUp, ChevronDown, ArrowUpDown
} from 'lucide-react';
import { getApiBaseUrl } from '@/lib/api';

type ExamOverview = {
  total_sections: number;
  total_students: number;
  total_faculty_invigilators: number;
  total_exam_halls: number;
  sections: any[];
  sections_by_year: Record<string, any[]>;
  theory_subjects: any[];
  invigilator_pool: any[];
  exam_halls: any[];
};

export const ExamSchedulerPanel: React.FC<{ versionId?: number }> = ({ versionId }) => {
  const [examType, setExamType] = useState('MID_TERM_1');
  const [startDate, setStartDate] = useState('2026-10-12');
  const [numDays, setNumDays] = useState(6);
  const [spacingFactor, setSpacingFactor] = useState(0.5);
  
  // Cohort Selection
  const [selectedCohortPreset, setSelectedCohortPreset] = useState<'ALL' | 'YEAR_2' | 'YEAR_3' | 'YEAR_4' | 'CUSTOM'>('ALL');
  const [selectedSections, setSelectedSections] = useState<string[]>([]);

  // Pre-generation Data Inspection Tab
  const [inspectTab, setInspectTab] = useState<'SECTIONS' | 'SUBJECTS' | 'FACULTY' | 'HALLS' | 'NONE'>('NONE');
  const [inspectSearch, setInspectSearch] = useState('');

  // Results & View Mode
  const [loading, setLoading] = useState(false);
  const [loadingOverview, setLoadingOverview] = useState(false);
  const [overviewData, setOverviewData] = useState<ExamOverview | null>(null);
  const [examResult, setExamResult] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);
  
  // Results view mode
  const [resultViewMode, setResultViewMode] = useState<'MASTER' | 'BY_SECTION' | 'BY_FACULTY' | 'BY_HALL'>('MASTER');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedSectionFilter, setSelectedSectionFilter] = useState('');
  const [selectedFacultyFilter, setSelectedFacultyFilter] = useState('');
  const [sessionFilter, setSessionFilter] = useState<'ALL' | 'MORNING' | 'AFTERNOON'>('ALL');
  const [page, setPage] = useState(1);
  const pageSize = 15;
  const [examSortBy, setExamSortBy] = useState<'DATE' | 'SESSION' | 'SECTION' | 'SUBJECT'>('DATE');
  const [examSortOrder, setExamSortOrder] = useState<'asc' | 'desc'>('asc');

  const toggleExamSort = (col: 'DATE' | 'SESSION' | 'SECTION' | 'SUBJECT') => {
    if (examSortBy === col) {
      setExamSortOrder((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setExamSortBy(col);
      setExamSortOrder('asc');
    }
  };

  const sortSectionNames = (a: string, b: string) => {
    const parseRoman = (s: string) => {
      if (/^IV\b/i.test(s)) return 4;
      if (/^III\b/i.test(s)) return 3;
      if (/^II\b/i.test(s)) return 2;
      if (/^I\b/i.test(s)) return 1;
      const m = s.match(/\d+/);
      return m ? parseInt(m[0], 10) : 99;
    };
    const yA = parseRoman(a);
    const yB = parseRoman(b);
    if (yA !== yB) return yA - yB;
    return a.localeCompare(b, undefined, { numeric: true });
  };

  const apiBase = getApiBaseUrl();

  // Load Exam Overview on mount
  useEffect(() => {
    setLoadingOverview(true);
    fetch(`${apiBase}/api/v1/agent/exam/overview`)
      .then((r) => {
        if (!r.ok) throw new Error('Failed to load exam overview');
        return r.json();
      })
      .then((data: ExamOverview) => {
        setOverviewData(data);
      })
      .catch((err) => {
        console.error('Error fetching exam overview:', err);
      })
      .finally(() => {
        setLoadingOverview(false);
      });
  }, [apiBase]);

  // Update target sections when cohort preset changes
  useEffect(() => {
    if (!overviewData) return;
    const findSections = (yr: number) => {
      const byYear = overviewData.sections_by_year || {};
      for (const [key, val] of Object.entries(byYear)) {
        const k = key.toLowerCase();
        if (yr === 2 && (k.includes('2') || k.includes('ii') || k === '2')) return (val || []).map((s: any) => s.name);
        if (yr === 3 && (k.includes('3') || k.includes('iii') || k === '3')) return (val || []).map((s: any) => s.name);
        if (yr === 4 && (k.includes('4') || k.includes('iv') || k === '4')) return (val || []).map((s: any) => s.name);
      }
      return [];
    };

    if (selectedCohortPreset === 'ALL') {
      setSelectedSections([]);
    } else if (selectedCohortPreset === 'YEAR_2') {
      setSelectedSections(findSections(2));
    } else if (selectedCohortPreset === 'YEAR_3') {
      setSelectedSections(findSections(3));
    } else if (selectedCohortPreset === 'YEAR_4') {
      setSelectedSections(findSections(4));
    }
  }, [selectedCohortPreset, overviewData]);

  const handleGenerate = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${apiBase}/api/v1/agent/exam/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          exam_type: examType,
          start_date: startDate,
          num_days: Number(numDays),
          spacing_factor: Number(spacingFactor),
          target_sections: selectedSections.length > 0 ? selectedSections : undefined
        })
      });
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail || 'Exam schedule generation failed');
      }
      const data = await res.json();
      setExamResult(data);
      setPage(1);
      // Auto-set section filter to first scheduled section
      if (data.scheduled_exams && data.scheduled_exams.length > 0) {
        setSelectedSectionFilter(data.scheduled_exams[0].section);
        const firstInv = data.scheduled_exams[0].invigilators?.[0];
        if (firstInv) setSelectedFacultyFilter(firstInv);
      }
    } catch (err: any) {
      setError(err.message || 'Error generating exam schedule');
    } finally {
      setLoading(false);
    }
  };

  const handleExportCSV = () => {
    if (!examResult?.scheduled_exams) return;
    const headers = ["Date", "Session", "Time Window", "Section", "Subject", "Exam Hall", "Invigilators", "Course Faculty"];
    const rows = examResult.scheduled_exams.map((ex: any) => [
      `"${ex.date}"`,
      `"${ex.session}"`,
      `"${ex.time_window || ''}"`,
      `"${ex.section}"`,
      `"${ex.subject}"`,
      `"${(ex.allocated_rooms || []).join('; ')}"`,
      `"${(ex.invigilators || []).join('; ')}"`,
      `"${(ex.course_teachers || []).join('; ')}"`
    ]);
    const csvContent = [headers.join(","), ...rows.map((r: any) => r.join(","))].join("\n");
    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", `VFSTR_${examType}_Exam_Timetable.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  // Filtered & Sorted exams for Master View
  const filteredExams = useMemo(() => {
    const list = (examResult?.scheduled_exams || []).filter((ex: any) => {
      if (sessionFilter !== 'ALL' && ex.session !== sessionFilter) return false;
      if (!searchQuery) return true;
      const q = searchQuery.toLowerCase();
      return (
        (ex.section || '').toLowerCase().includes(q) ||
        (ex.subject || '').toLowerCase().includes(q) ||
        (ex.allocated_rooms || []).some((r: string) => r.toLowerCase().includes(q)) ||
        (ex.invigilators || []).some((inv: string) => inv.toLowerCase().includes(q)) ||
        (ex.course_teachers || []).some((ct: string) => ct.toLowerCase().includes(q))
      );
    });

    return [...list].sort((a: any, b: any) => {
      let diff = 0;
      switch (examSortBy) {
        case 'DATE':
          diff = (a.date || '').localeCompare(b.date || '');
          if (diff === 0) diff = (a.period || 0) - (b.period || 0);
          break;
        case 'SECTION':
          diff = sortSectionNames(a.section || '', b.section || '');
          break;
        case 'SUBJECT':
          diff = (a.subject || '').localeCompare(b.subject || '');
          break;
        case 'SESSION':
          diff = (a.session || '').localeCompare(b.session || '');
          break;
      }
      return examSortOrder === 'desc' ? -diff : diff;
    });
  }, [examResult, searchQuery, sessionFilter, examSortBy, examSortOrder]);

  // Section-specific exams
  const sectionExams = useMemo(() => {
    if (!examResult?.scheduled_exams || !selectedSectionFilter) return [];
    return examResult.scheduled_exams.filter((ex: any) => ex.section === selectedSectionFilter);
  }, [examResult, selectedSectionFilter]);

  // Faculty-specific duties
  const facultyDuties = useMemo(() => {
    if (!examResult?.scheduled_exams || !selectedFacultyFilter) return [];
    return examResult.scheduled_exams.filter((ex: any) => 
      (ex.invigilators || []).includes(selectedFacultyFilter)
    );
  }, [examResult, selectedFacultyFilter]);

  // Distinct section names in result, sorted naturally by Year II -> III -> IV
  const resultSections = useMemo<string[]>(() => {
    if (!examResult?.scheduled_exams) return [];
    const secSet = new Set<string>();
    examResult.scheduled_exams.forEach((ex: any) => {
      if (ex.section) secSet.add(String(ex.section));
    });
    return Array.from(secSet).sort(sortSectionNames);
  }, [examResult]);

  // Invigilator duties summary list sorted by duty count desc
  const sortedInvigilators = useMemo(() => {
    if (!examResult?.invigilator_duties_summary) return [];
    return Object.entries(examResult.invigilator_duties_summary)
      .map(([name, count]) => ({ name, count: Number(count) }))
      .sort((a, b) => b.count - a.count);
  }, [examResult]);

  const totalPages = Math.max(1, Math.ceil(filteredExams.length / pageSize));
  const currentExams = filteredExams.slice((page - 1) * pageSize, page * pageSize);

  return (
    <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-6 shadow-sm space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="p-2.5 bg-purple-100 dark:bg-purple-950/60 text-purple-700 dark:text-purple-400 rounded-lg">
            <Calendar className="w-6 h-6" />
          </div>
          <div>
            <h2 className="text-lg font-bold text-slate-900 dark:text-white flex items-center gap-2">
              Autonomous Exam Timetable Generator
              <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-purple-100 dark:bg-purple-950 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800">
                CP-SAT Constraint Engine
              </span>
            </h2>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              Generate zero-clash institutional examination timetables with 50% desk spacing, morning/afternoon session balancing, and non-conflicting invigilation duties.
            </p>
          </div>
        </div>
      </div>

      {/* LIVE DATABASE METRICS & DATA INSPECTION BAR */}
      {overviewData && (
        <div className="p-4 rounded-xl border border-purple-200 dark:border-purple-900/50 bg-gradient-to-r from-purple-50/60 via-slate-50 to-indigo-50/40 dark:from-purple-950/20 dark:via-slate-850 dark:to-indigo-950/20 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-purple-600 dark:text-purple-400" />
              <span className="text-xs font-bold text-slate-900 dark:text-white uppercase tracking-wider">
                Live ACSE Academic Metadata
              </span>
            </div>
            {/* Apple HIG Segmented Action Group for Metadata Inspection */}
            <div
              role="group"
              aria-label="Academic metadata inspection drawers"
              className="inline-flex p-1 rounded-xl bg-purple-100/70 dark:bg-slate-800 border border-purple-200/80 dark:border-slate-700 text-xs font-semibold flex-wrap gap-1"
            >
              <button
                type="button"
                aria-pressed={inspectTab === 'SECTIONS'}
                onClick={() => setInspectTab(inspectTab === 'SECTIONS' ? 'NONE' : 'SECTIONS')}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-purple-500 ${
                  inspectTab === 'SECTIONS'
                    ? 'bg-purple-600 text-white shadow-xs'
                    : 'bg-white/80 dark:bg-slate-900 text-slate-700 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-800'
                }`}
              >
                <Users className="w-3.5 h-3.5 text-purple-500" />
                {overviewData.total_sections} Sections ({overviewData.total_students} Students)
              </button>
              <button
                type="button"
                aria-pressed={inspectTab === 'SUBJECTS'}
                onClick={() => setInspectTab(inspectTab === 'SUBJECTS' ? 'NONE' : 'SUBJECTS')}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-indigo-500 ${
                  inspectTab === 'SUBJECTS'
                    ? 'bg-purple-600 text-white shadow-xs'
                    : 'bg-white/80 dark:bg-slate-900 text-slate-700 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-800'
                }`}
              >
                <BookOpen className="w-3.5 h-3.5 text-indigo-500" />
                {overviewData.theory_subjects.length} Theory Subjects
              </button>
              <button
                type="button"
                aria-pressed={inspectTab === 'FACULTY'}
                onClick={() => setInspectTab(inspectTab === 'FACULTY' ? 'NONE' : 'FACULTY')}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-emerald-500 ${
                  inspectTab === 'FACULTY'
                    ? 'bg-purple-600 text-white shadow-xs'
                    : 'bg-white/80 dark:bg-slate-900 text-slate-700 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-800'
                }`}
              >
                <UserCheck className="w-3.5 h-3.5 text-emerald-500" />
                {overviewData.total_faculty_invigilators} Invigilators
              </button>
              <button
                type="button"
                aria-pressed={inspectTab === 'HALLS'}
                onClick={() => setInspectTab(inspectTab === 'HALLS' ? 'NONE' : 'HALLS')}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-amber-500 ${
                  inspectTab === 'HALLS'
                    ? 'bg-purple-600 text-white shadow-xs'
                    : 'bg-white/80 dark:bg-slate-900 text-slate-700 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-800'
                }`}
              >
                <Building className="w-3.5 h-3.5 text-amber-500" />
                {overviewData.total_exam_halls} Exam Halls
              </button>
            </div>
          </div>

          {/* Interactive Inspection Drawers */}
          {inspectTab !== 'NONE' && (
            <div className="pt-3 border-t border-purple-100 dark:border-purple-900/40 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <input
                  type="text"
                  placeholder={`Search in ${inspectTab.toLowerCase()}...`}
                  value={inspectSearch}
                  onChange={(e) => setInspectSearch(e.target.value)}
                  className="text-xs px-3 py-1.5 rounded-lg border dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white max-w-xs"
                />
                <span className="text-[11px] text-slate-400">
                  Click any chip to inspect or copy
                </span>
              </div>

              {/* SECTIONS DRAWER */}
              {inspectTab === 'SECTIONS' && (
                <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-2 max-h-48 overflow-y-auto p-1">
                  {overviewData.sections
                    .filter((s) => !inspectSearch || s.name.toLowerCase().includes(inspectSearch.toLowerCase()))
                    .map((s) => (
                      <div
                        key={s.id}
                        className="p-2 rounded-lg bg-white dark:bg-slate-800 border border-purple-100 dark:border-slate-700 text-xs shadow-2xs"
                      >
                        <div className="font-bold text-slate-900 dark:text-white truncate">{s.name}</div>
                        <div className="text-[10px] text-slate-400">Year {s.year_level || 2} • {s.strength || 60} Students</div>
                      </div>
                    ))}
                </div>
              )}

              {/* SUBJECTS DRAWER */}
              {inspectTab === 'SUBJECTS' && (
                <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-2 max-h-48 overflow-y-auto p-1">
                  {overviewData.theory_subjects
                    .filter((s) => 
                      !inspectSearch || 
                      s.code.toLowerCase().includes(inspectSearch.toLowerCase()) || 
                      (s.full_name || '').toLowerCase().includes(inspectSearch.toLowerCase())
                    )
                    .map((s) => (
                      <div
                        key={s.id}
                        className="p-2 rounded-lg bg-white dark:bg-slate-800 border border-indigo-100 dark:border-slate-700 text-xs shadow-2xs"
                      >
                        <div className="font-bold text-indigo-700 dark:text-indigo-400 truncate">{s.code}</div>
                        <div className="text-[10px] text-slate-500 dark:text-slate-400 truncate">{s.full_name}</div>
                      </div>
                    ))}
                </div>
              )}

              {/* FACULTY DRAWER */}
              {inspectTab === 'FACULTY' && (
                <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-2 max-h-48 overflow-y-auto p-1">
                  {overviewData.invigilator_pool
                    .filter((f) => !inspectSearch || f.name.toLowerCase().includes(inspectSearch.toLowerCase()) || (f.designation || '').toLowerCase().includes(inspectSearch.toLowerCase()))
                    .map((f) => (
                      <div
                        key={f.id}
                        className="p-2 rounded-lg bg-white dark:bg-slate-800 border border-emerald-100 dark:border-slate-700 text-xs shadow-2xs"
                      >
                        <div className="font-bold text-slate-900 dark:text-white truncate">{f.name}</div>
                        <div className="text-[10px] text-slate-400 truncate">{f.designation}</div>
                      </div>
                    ))}
                </div>
              )}

              {/* HALLS DRAWER */}
              {inspectTab === 'HALLS' && (
                <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-2 max-h-48 overflow-y-auto p-1">
                  {overviewData.exam_halls
                    .filter((h) => !inspectSearch || h.code.toLowerCase().includes(inspectSearch.toLowerCase()))
                    .map((h) => (
                      <div
                        key={h.id}
                        className="p-2 rounded-lg bg-white dark:bg-slate-800 border border-amber-100 dark:border-slate-700 text-xs shadow-2xs"
                      >
                        <div className="font-bold text-amber-700 dark:text-amber-400 truncate">{h.code}</div>
                        <div className="text-[10px] text-slate-400">Total: {h.total_capacity} | Exam: {h.exam_capacity_50} seats</div>
                      </div>
                    ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Control Form & Cohort Targeter */}
      <div className="p-4 bg-slate-50 dark:bg-slate-800/50 rounded-xl border border-slate-200 dark:border-slate-700 space-y-4">
        {/* Apple HIG Segmented Control for Cohort Preset */}
        <div>
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5 flex items-center justify-between">
            <span>Target Student Cohort</span>
            <span className="text-xs text-purple-600 dark:text-purple-400 font-bold">
              {selectedSections.length === 0 ? 'All 44 ACSE Sections' : `${selectedSections.length} Sections Selected`}
            </span>
          </label>
          <div
            role="radiogroup"
            aria-label="Target student cohort preset"
            className="inline-flex p-1 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold flex-wrap gap-1"
          >
            {[
              { id: 'ALL', label: 'All Sections (44 Sections)' },
              { id: 'YEAR_2', label: '2nd Year Cohort' },
              { id: 'YEAR_3', label: '3rd Year Cohort' },
              { id: 'YEAR_4', label: '4th Year Cohort' },
            ].map((p) => (
              <button
                key={p.id}
                type="button"
                role="radio"
                aria-checked={selectedCohortPreset === p.id}
                onClick={() => setSelectedCohortPreset(p.id as any)}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-purple-500 ${
                  selectedCohortPreset === p.id
                    ? 'bg-purple-600 text-white shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        {/* Form Inputs Grid */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4 pt-1">
          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Exam Type</label>
            <select
              className="w-full text-xs px-3 py-2.5 border rounded-lg dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white font-medium cursor-pointer"
              value={examType}
              onChange={(e) => setExamType(e.target.value)}
            >
              <option value="MID_TERM_1">Mid-Term Exam 1</option>
              <option value="MID_TERM_2">Mid-Term Exam 2</option>
              <option value="END_SEMESTER">Final Semester Exam</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Start Date</label>
            <input
              type="date"
              className="w-full text-xs px-3 py-2.5 border rounded-lg dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white font-medium"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Exam Window Duration</label>
            <select
              className="w-full text-xs px-3 py-2.5 border rounded-lg dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white font-medium cursor-pointer"
              value={numDays}
              onChange={(e) => setNumDays(Number(e.target.value))}
            >
              {[4, 5, 6, 7, 8, 10, 12].map((d) => (
                <option key={d} value={d}>{d} Examination Days</option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Student Desk Spacing</label>
            <div className="flex gap-2">
              <select
                className="w-full text-xs px-3 py-2.5 border rounded-lg dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white font-medium cursor-pointer"
                value={spacingFactor}
                onChange={(e) => setSpacingFactor(Number(e.target.value))}
              >
                <option value={0.5}>50% Room (1-Seat Gap Cheating Guard)</option>
                <option value={0.65}>65% Capacity (Standard Spacing)</option>
                <option value={1.0}>100% Full Seating</option>
              </select>
              <button
                onClick={handleGenerate}
                disabled={loading}
                className="px-4 py-2.5 bg-purple-600 hover:bg-purple-700 text-white rounded-lg text-xs font-bold flex items-center gap-1.5 transition-all disabled:opacity-50 cursor-pointer whitespace-nowrap shadow-xs"
              >
                {loading ? (
                  <>
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                    Solving...
                  </>
                ) : (
                  <>
                    <Play className="w-3.5 h-3.5" />
                    Generate Schedule
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-red-50 dark:bg-red-950/40 text-red-700 dark:text-red-300 text-sm border border-red-200 dark:border-red-800 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          {error}
        </div>
      )}

      {/* GENERATED EXAM RESULTS */}
      {examResult && (
        <div className="space-y-6 pt-2">
          {/* Key Metrics Stats Row */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="p-3.5 bg-emerald-50 dark:bg-emerald-950/30 rounded-xl border border-emerald-200 dark:border-emerald-800">
              <span className="text-[11px] text-emerald-600 dark:text-emerald-400 font-semibold uppercase tracking-wider">Hard Constraint Clashes</span>
              <p className="text-xl font-black text-emerald-800 dark:text-emerald-200 flex items-center gap-1.5 mt-0.5">
                <CheckCircle2 className="w-5 h-5 text-emerald-600" /> 0 Clashes
              </p>
            </div>
            <div className="p-3.5 bg-purple-50 dark:bg-purple-950/30 rounded-xl border border-purple-200 dark:border-purple-800">
              <span className="text-[11px] text-purple-600 dark:text-purple-400 font-semibold uppercase tracking-wider">Total Exam Papers</span>
              <p className="text-xl font-black text-purple-900 dark:text-purple-200 mt-0.5">
                {examResult.total_exams_scheduled} Papers Scheduled
              </p>
            </div>
            <div className="p-3.5 bg-slate-50 dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700">
              <span className="text-[11px] text-slate-500 font-semibold uppercase tracking-wider">Desk Spacing Cap</span>
              <p className="text-xl font-black text-slate-900 dark:text-white mt-0.5">
                {examResult.spacing_factor * 100}% Capacity
              </p>
            </div>
            <div className="p-3.5 bg-slate-50 dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700">
              <span className="text-[11px] text-slate-500 font-semibold uppercase tracking-wider">Solver Generation Speed</span>
              <p className="text-xl font-black text-slate-900 dark:text-white mt-0.5">
                {examResult.execution_time_ms} ms
              </p>
            </div>
          </div>

          {/* Apple HIG Segmented Control for Result View Mode */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-200 dark:border-slate-800 pb-2">
            <div
              role="tablist"
              aria-label="Exam timetable view options"
              className="inline-flex p-1 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold flex-wrap gap-1"
            >
              <button
                type="button"
                role="tab"
                aria-selected={resultViewMode === 'MASTER'}
                onClick={() => setResultViewMode('MASTER')}
                className={`px-3.5 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-purple-500 ${
                  resultViewMode === 'MASTER'
                    ? 'bg-purple-600 text-white shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                Master Schedule Table
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={resultViewMode === 'BY_SECTION'}
                onClick={() => setResultViewMode('BY_SECTION')}
                className={`px-3.5 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-purple-500 ${
                  resultViewMode === 'BY_SECTION'
                    ? 'bg-purple-600 text-white shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                Section Timetable View
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={resultViewMode === 'BY_FACULTY'}
                onClick={() => setResultViewMode('BY_FACULTY')}
                className={`px-3.5 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-purple-500 ${
                  resultViewMode === 'BY_FACULTY'
                    ? 'bg-purple-600 text-white shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                Teacher Invigilation Roster
              </button>
            </div>

            <button
              type="button"
              onClick={handleExportCSV}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-purple-200 dark:border-purple-800 bg-purple-50 dark:bg-purple-950/40 text-purple-700 dark:text-purple-300 font-bold text-xs hover:bg-purple-100 transition-all cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" /> Export Timetable CSV
            </button>
          </div>

          {/* VIEW 1: MASTER SCHEDULE */}
          {resultViewMode === 'MASTER' && (
            <div className="space-y-4">
              {/* Filter & Search Bar */}
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="relative flex-1 max-w-sm">
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => {
                      setSearchQuery(e.target.value);
                      setPage(1);
                    }}
                    placeholder="Search section, subject, room, or invigilator..."
                    className="w-full text-xs px-3 py-2 border rounded-lg dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white placeholder-slate-400 outline-none focus:ring-2 focus:ring-purple-500"
                  />
                </div>
                <div className="flex items-center gap-2">
                  {/* Apple HIG Segmented Control for Session Filter */}
                  <div
                    role="radiogroup"
                    aria-label="Filter by exam session"
                    className="inline-flex p-1 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold"
                  >
                    {(['ALL', 'MORNING', 'AFTERNOON'] as const).map((s) => (
                      <button
                        key={s}
                        type="button"
                        role="radio"
                        aria-checked={sessionFilter === s}
                        onClick={() => {
                          setSessionFilter(s);
                          setPage(1);
                        }}
                        className={`px-3 py-1 rounded-lg font-bold text-xs transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-purple-500 ${
                          sessionFilter === s
                            ? 'bg-white dark:bg-slate-900 text-purple-700 dark:text-purple-400 shadow-xs'
                            : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                        }`}
                      >
                        {s}
                      </button>
                    ))}
                  </div>
                  <span className="text-xs font-semibold text-slate-500">
                    Showing {filteredExams.length} of {examResult.total_exams_scheduled} papers
                  </span>
                </div>
              </div>

              {/* Master Table */}
              <div className="border border-slate-200 dark:border-slate-800 rounded-xl overflow-x-auto shadow-2xs">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-100 dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 select-none">
                    <tr>
                      <th
                        onClick={() => toggleExamSort('DATE')}
                        className="py-2.5 px-3 font-bold cursor-pointer hover:bg-slate-200/60 dark:hover:bg-slate-700 transition-colors"
                        title="Sort by Exam Date"
                      >
                        <div className="flex items-center gap-1">
                          <span>Exam Date</span>
                          {examSortBy === 'DATE' ? (
                            examSortOrder === 'asc' ? <ChevronUp className="w-3 h-3 text-purple-600" /> : <ChevronDown className="w-3 h-3 text-purple-600" />
                          ) : (
                            <ArrowUpDown className="w-3 h-3 opacity-30 hover:opacity-100" />
                          )}
                        </div>
                      </th>
                      <th
                        onClick={() => toggleExamSort('SESSION')}
                        className="py-2.5 px-3 font-bold cursor-pointer hover:bg-slate-200/60 dark:hover:bg-slate-700 transition-colors"
                        title="Sort by Session"
                      >
                        <div className="flex items-center gap-1">
                          <span>Session</span>
                          {examSortBy === 'SESSION' ? (
                            examSortOrder === 'asc' ? <ChevronUp className="w-3 h-3 text-purple-600" /> : <ChevronDown className="w-3 h-3 text-purple-600" />
                          ) : (
                            <ArrowUpDown className="w-3 h-3 opacity-30 hover:opacity-100" />
                          )}
                        </div>
                      </th>
                      <th
                        onClick={() => toggleExamSort('SECTION')}
                        className="py-2.5 px-3 font-bold cursor-pointer hover:bg-slate-200/60 dark:hover:bg-slate-700 transition-colors"
                        title="Sort by Section Cohort"
                      >
                        <div className="flex items-center gap-1">
                          <span>Section</span>
                          {examSortBy === 'SECTION' ? (
                            examSortOrder === 'asc' ? <ChevronUp className="w-3 h-3 text-purple-600" /> : <ChevronDown className="w-3 h-3 text-purple-600" />
                          ) : (
                            <ArrowUpDown className="w-3 h-3 opacity-30 hover:opacity-100" />
                          )}
                        </div>
                      </th>
                      <th
                        onClick={() => toggleExamSort('SUBJECT')}
                        className="py-2.5 px-3 font-bold cursor-pointer hover:bg-slate-200/60 dark:hover:bg-slate-700 transition-colors"
                        title="Sort by Subject Code"
                      >
                        <div className="flex items-center gap-1">
                          <span>Subject Code</span>
                          {examSortBy === 'SUBJECT' ? (
                            examSortOrder === 'asc' ? <ChevronUp className="w-3 h-3 text-purple-600" /> : <ChevronDown className="w-3 h-3 text-purple-600" />
                          ) : (
                            <ArrowUpDown className="w-3 h-3 opacity-30 hover:opacity-100" />
                          )}
                        </div>
                      </th>
                      <th className="py-2.5 px-3 font-bold">Exam Venues</th>
                      <th className="py-2.5 px-3 font-bold">Invigilators</th>
                      <th className="py-2.5 px-3 font-bold">Course Faculty</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 dark:divide-slate-800 text-slate-800 dark:text-slate-200">
                    {currentExams.map((ex: any, idx: number) => (
                      <tr key={idx} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
                        <td className="py-2.5 px-3 font-semibold text-slate-900 dark:text-white">{ex.date}</td>
                        <td className="py-2.5 px-3">
                          <span className={`px-2 py-0.5 rounded text-[11px] font-bold ${
                            ex.session === 'MORNING'
                              ? 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300'
                              : 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300'
                          }`}>
                            {ex.session} ({ex.time_window})
                          </span>
                        </td>
                        <td className="py-2.5 px-3 font-bold text-slate-900 dark:text-white">{ex.section}</td>
                        <td className="py-2.5 px-3 font-bold text-purple-700 dark:text-purple-400">{ex.subject}</td>
                        <td className="py-2.5 px-3 font-medium text-slate-700 dark:text-slate-300">{ex.allocated_rooms.join(', ')}</td>
                        <td className="py-2.5 px-3 text-slate-700 dark:text-slate-300 font-medium">
                          {ex.invigilators.join(', ')}
                        </td>
                        <td className="py-2.5 px-3 text-[11px] text-slate-500 dark:text-slate-400">
                          {ex.course_teachers && ex.course_teachers.length > 0
                            ? ex.course_teachers.join(', ')
                            : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Pagination Controls */}
              {totalPages > 1 && (
                <div className="flex items-center justify-between text-xs pt-1">
                  <span className="text-slate-500">
                    Page {page} of {totalPages}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={page <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                      className="px-2.5 py-1 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-40 hover:bg-slate-100 dark:hover:bg-slate-800 font-semibold"
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      disabled={page >= totalPages}
                      onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                      className="px-2.5 py-1 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-40 hover:bg-slate-100 dark:hover:bg-slate-800 font-semibold"
                    >
                      Next
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* VIEW 2: BY SECTION */}
          {resultViewMode === 'BY_SECTION' && (
            <div className="space-y-4">
              <div className="flex items-center gap-3">
                <label className="text-xs font-bold text-slate-700 dark:text-slate-300 whitespace-nowrap">
                  Select Section:
                </label>
                <select
                  value={selectedSectionFilter}
                  onChange={(e) => setSelectedSectionFilter(e.target.value)}
                  className="text-xs px-3 py-2 border rounded-lg dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white font-bold cursor-pointer"
                >
                  {resultSections.map((sec) => (
                    <option key={sec} value={sec}>{sec}</option>
                  ))}
                </select>
                <span className="text-xs text-slate-500 font-medium">
                  {sectionExams.length} Examination Papers Scheduled
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                {sectionExams.map((ex: any, idx: number) => (
                  <div
                    key={idx}
                    className="p-4 rounded-xl border border-purple-200 dark:border-purple-900/60 bg-purple-50/20 dark:bg-purple-950/20 space-y-2 shadow-2xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-slate-900 dark:text-white">{ex.date}</span>
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                        ex.session === 'MORNING'
                          ? 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300'
                          : 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300'
                      }`}>
                        {ex.session}
                      </span>
                    </div>
                    <div className="text-base font-extrabold text-purple-700 dark:text-purple-400">
                      {ex.subject}
                    </div>
                    <div className="space-y-1 text-xs text-slate-600 dark:text-slate-300 pt-1 border-t border-slate-100 dark:border-slate-800">
                      <div className="flex justify-between">
                        <span>Time:</span>
                        <span className="font-semibold">{ex.time_window}</span>
                      </div>
                      <div className="flex justify-between">
                        <span>Exam Venues:</span>
                        <span className="font-semibold">{ex.allocated_rooms.join(', ')}</span>
                      </div>
                      <div className="flex justify-between">
                        <span>Invigilator:</span>
                        <span className="font-semibold text-slate-900 dark:text-white">{ex.invigilators.join(', ')}</span>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* VIEW 3: BY TEACHER / INVIGILATION ROSTER */}
          {resultViewMode === 'BY_FACULTY' && (
            <div className="space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <label className="text-xs font-bold text-slate-700 dark:text-slate-300 whitespace-nowrap">
                    Select Teacher:
                  </label>
                  <select
                    value={selectedFacultyFilter}
                    onChange={(e) => setSelectedFacultyFilter(e.target.value)}
                    className="text-xs px-3 py-2 border rounded-lg dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white font-bold cursor-pointer"
                  >
                    {sortedInvigilators.map((inv) => (
                      <option key={inv.name} value={inv.name}>
                        {inv.name} ({inv.count} Duties)
                      </option>
                    ))}
                  </select>
                </div>
                <span className="text-xs font-semibold text-slate-500">
                  Total Invigilators with Duties: {sortedInvigilators.length} Teachers
                </span>
              </div>

              {/* Selected Faculty Duty Breakdown */}
              <div className="p-4 rounded-xl border border-emerald-200 dark:border-emerald-900/60 bg-emerald-50/20 dark:bg-emerald-950/20 space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-bold text-slate-900 dark:text-white uppercase tracking-wider">
                    Duties for {selectedFacultyFilter} ({facultyDuties.length} Sessions Assigned)
                  </h4>
                  <span className="px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-900 text-emerald-800 dark:text-emerald-200 text-[10px] font-bold">
                    Zero Self-Invigilation (EC-05 Compliant)
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                  {facultyDuties.map((ex: any, idx: number) => (
                    <div
                      key={idx}
                      className="p-3.5 rounded-lg bg-white dark:bg-slate-800 border border-emerald-100 dark:border-slate-700 text-xs space-y-1.5 shadow-2xs"
                    >
                      <div className="flex justify-between items-center">
                        <span className="font-bold text-slate-900 dark:text-white">{ex.date}</span>
                        <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-slate-100 dark:bg-slate-700">
                          {ex.session}
                        </span>
                      </div>
                      <div className="font-semibold text-purple-700 dark:text-purple-400">
                        {ex.subject} ({ex.section})
                      </div>
                      <div className="text-[11px] text-slate-500 flex justify-between">
                        <span>Halls:</span>
                        <span className="font-bold text-slate-800 dark:text-slate-200">{ex.allocated_rooms.join(', ')}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Equity Roster Overview Table */}
              <div className="border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden shadow-2xs">
                <div className="p-3 bg-slate-100 dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700 text-xs font-bold text-slate-800 dark:text-slate-200">
                  Invigilator Duty Distribution Equity
                </div>
                <div className="max-h-60 overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800 text-xs">
                  {sortedInvigilators.map((inv) => (
                    <div
                      key={inv.name}
                      onClick={() => setSelectedFacultyFilter(inv.name)}
                      className={`p-2.5 px-4 flex items-center justify-between cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors ${
                        selectedFacultyFilter === inv.name ? 'bg-purple-50/60 dark:bg-purple-950/30 font-bold' : ''
                      }`}
                    >
                      <span className="text-slate-900 dark:text-white">{inv.name}</span>
                      <span className="px-2 py-0.5 rounded-full bg-purple-100 text-purple-800 dark:bg-purple-900 dark:text-purple-200 font-mono text-[11px] font-bold">
                        {inv.count} Duties
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
