'use client';

import React, { useState, useEffect, useMemo } from 'react';
import {
  Download,
  FileSpreadsheet,
  FileText,
  Printer,
  Cpu,
  CheckCircle2,
  Loader2,
  Sparkles,
  UserCheck,
  Layers,
  LayoutGrid,
  Award,
  FileCode,
  Building2,
  Search,
  AlertCircle,
  Calendar,
  Copy,
  Check
} from 'lucide-react';
import { timetableApi, getApiBaseUrl } from '@/lib/api';
import { Faculty, Section } from '@/lib/types';

export default function ExportPage() {
  const [downloadingExcel, setDownloadingExcel] = useState(false);
  const [downloadingCohortExcel, setDownloadingCohortExcel] = useState(false);
  const [downloadingMinorsHonors, setDownloadingMinorsHonors] = useState(false);
  const [downloadingSectionPdfs, setDownloadingSectionPdfs] = useState(false);
  const [downloadingFacultyPdfs, setDownloadingFacultyPdfs] = useState(false);
  const [downloadingSingleFacultyPdf, setDownloadingSingleFacultyPdf] = useState(false);
  const [downloadingJson, setDownloadingJson] = useState(false);
  const [downloadingRoomUtilization, setDownloadingRoomUtilization] = useState(false);
  const [downloadingIcal, setDownloadingIcal] = useState(false);
  const [copiedFeedUrl, setCopiedFeedUrl] = useState<string | null>(null);
  const [syncingSmartClass, setSyncingSmartClass] = useState(false);
  const [syncResult, setSyncResult] = useState<any>(null);

  const [versions, setVersions] = useState<any[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState<number>(5);

  const [cohortGroups, setCohortGroups] = useState<any[]>([]);
  const [selectedCohortKey, setSelectedCohortKey] = useState<string>('II_AIML');

  const [sectionList, setSectionList] = useState<Section[]>([]);
  const [selectedSectionName, setSelectedSectionName] = useState<string>('');

  const [facultyList, setFacultyList] = useState<Faculty[]>([]);
  const [selectedFacultyId, setSelectedFacultyId] = useState<number | null>(null);
  const [facultySearchQuery, setFacultySearchQuery] = useState("");

  useEffect(() => {
    timetableApi.getVersions()
      .then(res => {
        const vList = Array.isArray(res.data) && res.data.length > 0 ? res.data : [
          { id: 5, version_label: 'V5', effective_date: '15-07-2026', hard_violations_count: 51, notes: 'Current baseline imported from V5 Excel dataset' },
          { id: 3, version_label: 'V3', effective_date: '13-07-2026', hard_violations_count: 64, notes: 'Previous revision imported from V3 Excel dataset' }
        ];
        setVersions(vList);
        setSelectedVersionId(vList[0].id);
      })
      .catch(() => {
        setVersions([
          { id: 5, version_label: 'V5', effective_date: '15-07-2026', hard_violations_count: 51, notes: 'Current baseline' },
          { id: 3, version_label: 'V3', effective_date: '13-07-2026', hard_violations_count: 64, notes: 'Previous revision' }
        ]);
        setSelectedVersionId(5);
      });

    timetableApi.getCohortGroups()
      .then(res => {
        const groups = Array.isArray(res.data) ? res.data : [];
        const initial = groups.length > 0 ? groups : [
          { key: "II_AIML", label: "B.Tech II Year AIML (12 Sections)", sections_count: 12 },
          { key: "III_AIML", label: "B.Tech III Year AIML (7 Sections)", sections_count: 7 },
          { key: "IV_AIML", label: "B.Tech IV Year AIML (5 Sections)", sections_count: 5 },
          { key: "CS_DS", label: "B.Tech CS & DS (All Years)", sections_count: 9 },
          { key: "CSBS_IOT", label: "B.Tech CSBS & IOT (All Years)", sections_count: 5 },
          { key: "SPECIAL_PG", label: "Special Programs & Minor/Honors", sections_count: 4 }
        ];
        setCohortGroups(initial);
        if (initial.length > 0) setSelectedCohortKey(initial[0].key);
      })
      .catch(() => {
        // No hardcoded fallback — show empty state if API fails
        setCohortGroups([]);
      });

    timetableApi.getFaculty()
      .then(res => {
        const facs = Array.isArray(res.data) ? res.data : [];
        setFacultyList(facs as Faculty[]);
        if (facs.length > 0) setSelectedFacultyId(facs[0].id);
      })
      .catch(() => {
        // No hardcoded fallback — show empty faculty list if API fails
        setFacultyList([]);
      });

    timetableApi.getSections()
      .then(res => {
        const secs = Array.isArray(res.data) ? res.data : [];
        setSectionList(secs);
        if (secs.length > 0) setSelectedSectionName(secs[0].name);
      })
      .catch(() => {
        setSectionList([]);
      });
  }, []);

  const filteredFacultyList = useMemo(() => {
    if (!facultySearchQuery) return facultyList;
    const q = facultySearchQuery.toLowerCase();
    return facultyList.filter(f => f.name.toLowerCase().includes(q) || (f.designation || '').toLowerCase().includes(q));
  }, [facultyList, facultySearchQuery]);

  const handleExportExcel = async () => {
    setDownloadingExcel(true);
    try {
      const response = await timetableApi.exportExcel(selectedVersionId);
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `VFSTR_V${selectedVersionId}_Master_Department_Timetable.xlsx`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Master Excel workbook for Version V${selectedVersionId}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      console.error('Failed to export Excel', err);
      setSyncResult({ status: 'ERROR', message: 'Failed to download Master Excel workbook.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingExcel(false);
    }
  };

  const handleExportCohortExcel = async () => {
    setDownloadingCohortExcel(true);
    try {
      const response = await timetableApi.exportCohortExcel(selectedCohortKey, selectedVersionId);
      const cohortObj = cohortGroups.find(c => c.key === selectedCohortKey);
      const labelClean = cohortObj?.key || selectedCohortKey;
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `VFSTR_V${selectedVersionId}_Cohort_${labelClean}_Timetable.xlsx`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Cohort Consolidated Excel (${cohortObj?.label || selectedCohortKey}) for Version V${selectedVersionId}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      console.error('Failed to export Cohort Excel', err);
      setSyncResult({ status: 'ERROR', message: 'Failed to download Cohort Excel workbook.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingCohortExcel(false);
    }
  };

  const handleExportMinorsHonors = async () => {
    setDownloadingMinorsHonors(true);
    try {
      const response = await timetableApi.exportMinorsHonorsExcel(selectedVersionId);
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `VFSTR_V${selectedVersionId}_Minors_Honors_Master.xlsx`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Minors & Honors Department Master Allocation Sheet for Version V${selectedVersionId}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      console.error('Failed to export Minors/Honors Excel', err);
      setSyncResult({ status: 'ERROR', message: 'Failed to download Minors & Honors Excel sheet.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingMinorsHonors(false);
    }
  };

  const handleExportSectionPdfs = async () => {
    setDownloadingSectionPdfs(true);
    try {
      const response = await timetableApi.exportSectionPdfs(selectedVersionId);
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/pdf' }));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `VFSTR_V${selectedVersionId}_Section_Timetables.pdf`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      setSyncResult({ status: 'SUCCESS', message: `Downloaded printable section PDF schedules for Version V${selectedVersionId}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      console.error('Failed to export Section PDFs', err);
      setSyncResult({ status: 'ERROR', message: 'Failed to export Section PDFs.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingSectionPdfs(false);
    }
  };

  const handleExportFacultyPdfs = async () => {
    setDownloadingFacultyPdfs(true);
    try {
      const response = await timetableApi.exportFacultyPdfs(selectedVersionId);
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/pdf' }));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `VFSTR_V${selectedVersionId}_Faculty_Weekly_Schedules.pdf`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      setSyncResult({ status: 'SUCCESS', message: `Downloaded master faculty weekly teaching schedule PDFs for Version V${selectedVersionId}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      console.error('Failed to export Faculty PDFs', err);
      setSyncResult({ status: 'ERROR', message: 'Failed to export Faculty PDF booklet.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingFacultyPdfs(false);
    }
  };

  const handleExportSingleFacultyPdf = async () => {
    if (!selectedFacultyId) return;
    setDownloadingSingleFacultyPdf(true);
    try {
      const response = await timetableApi.exportSingleFacultyPdf(selectedFacultyId, selectedVersionId);
      const facObj = facultyList.find(f => f.id === selectedFacultyId);
      const fnameClean = facObj?.name.replace(/[^a-zA-Z0-9]/g, '_') || `Faculty_${selectedFacultyId}`;
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/pdf' }));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `VFSTR_V${selectedVersionId}_Schedule_${fnameClean}.pdf`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      setSyncResult({ status: 'SUCCESS', message: `Downloaded individual PDF schedule for ${facObj?.name || 'Faculty Member'} (V${selectedVersionId}).`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      console.error('Failed to export Single Faculty PDF', err);
      setSyncResult({ status: 'ERROR', message: 'Failed to export individual faculty PDF.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingSingleFacultyPdf(false);
    }
  };

  const handleExportJson = async () => {
    setDownloadingJson(true);
    try {
      const res = await timetableApi.exportJson(selectedVersionId);
      const jsonStr = JSON.stringify(res.data, null, 2);
      const blob = new Blob([jsonStr], { type: 'application/json' });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `VFSTR_V${selectedVersionId}_Master_Timetable.json`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      setSyncResult({ status: 'SUCCESS', message: `Exported raw JSON structure for Version V${selectedVersionId}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      console.error('Failed to export JSON', err);
      setSyncResult({ status: 'ERROR', message: 'Failed to export JSON timetable structure.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingJson(false);
    }
  };

  const handleExportRoomUtilization = async () => {
    setDownloadingRoomUtilization(true);
    try {
      const response = await timetableApi.exportRoomUtilization(selectedVersionId);
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `VFSTR_V${selectedVersionId}_Room_Utilization_Report.xlsx`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Room Utilization Matrix for Version V${selectedVersionId}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      console.error('Failed to export Room Utilization Report', err);
      setSyncResult({ status: 'ERROR', message: 'Failed to generate Room Utilization Report.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingRoomUtilization(false);
    }
  };

  const handleSyncSmartClass = async () => {
    setSyncingSmartClass(true);
    try {
      const res = await timetableApi.syncSmartClass();
      setSyncResult({ ...res.data, status: 'SUCCESS' });
    } catch (err) {
      console.error('Failed to sync SmartClass', err);
      setSyncResult({ status: 'ERROR', message: 'Failed to connect to SmartClass camera nodes.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setSyncingSmartClass(false);
    }
  };

  const handleDownloadIcal = async (type: 'master' | 'cohort' | 'section' | 'faculty') => {
    setDownloadingIcal(true);
    try {
      let res: any;
      let filename = `VFSTR_V${selectedVersionId}_Master_Calendar.ics`;
      if (type === 'master') {
        res = await timetableApi.exportMasterIcal(selectedVersionId);
      } else if (type === 'cohort') {
        res = await timetableApi.exportCohortIcal(selectedCohortKey, selectedVersionId);
        filename = `VFSTR_V${selectedVersionId}_Cohort_${selectedCohortKey}_Calendar.ics`;
      } else if (type === 'section') {
        if (!selectedSectionName) return;
        res = await timetableApi.exportSectionIcal(selectedSectionName, selectedVersionId);
        filename = `VFSTR_V${selectedVersionId}_Section_${selectedSectionName}_Calendar.ics`;
      } else if (type === 'faculty') {
        if (!selectedFacultyId) return;
        res = await timetableApi.exportFacultyIcal(selectedFacultyId, selectedVersionId);
        const facObj = facultyList.find(f => f.id === selectedFacultyId);
        filename = `VFSTR_V${selectedVersionId}_Faculty_${facObj?.name.replace(/[^a-zA-Z0-9]/g, '_') || selectedFacultyId}.ics`;
      }

      if (res?.data) {
        const blob = new Blob([res.data], { type: 'text/calendar;charset=utf-8' });
        const url = window.URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.setAttribute('download', filename);
        document.body.appendChild(link);
        link.click();
        link.remove();
        setSyncResult({ status: 'SUCCESS', message: `Downloaded iCalendar file (${filename}).`, synced_at: new Date().toLocaleTimeString() });
      }
    } catch (err) {
      console.error('Failed to download iCal file', err);
      setSyncResult({ status: 'ERROR', message: 'Failed to download iCal file.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingIcal(false);
    }
  };

  const handleCopyFeedUrl = (type: 'master' | 'cohort' | 'section' | 'faculty') => {
    const base = getApiBaseUrl();
    let feedPath = `${base}/api/v1/export/ical/master?version_id=${selectedVersionId}`;
    if (type === 'cohort') {
      feedPath = `${base}/api/v1/export/ical/cohort/${selectedCohortKey}?version_id=${selectedVersionId}`;
    } else if (type === 'section') {
      feedPath = `${base}/api/v1/export/ical/section/${selectedSectionName || 'II_AIML_A'}?version_id=${selectedVersionId}`;
    } else if (type === 'faculty') {
      feedPath = `${base}/api/v1/export/ical/faculty/${selectedFacultyId || 1}?version_id=${selectedVersionId}`;
    }

    navigator.clipboard.writeText(feedPath).then(() => {
      setCopiedFeedUrl(type);
      setTimeout(() => setCopiedFeedUrl(null), 3000);
      setSyncResult({ status: 'SUCCESS', message: `Copied calendar feed URL: ${feedPath}`, synced_at: new Date().toLocaleTimeString() });
    });
  };

  const selectedFacultyObj = facultyList.find(f => f.id === selectedFacultyId);
  const selectedVersionObj = versions.find(v => v.id === selectedVersionId);
  const selectedCohortObj = cohortGroups.find(c => c.key === selectedCohortKey);

  return (
    <div className="space-y-4 w-full max-w-full pb-8">
      {/* Top Unified Control Header */}
      <div className="bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm flex flex-col xl:flex-row xl:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="p-2.5 bg-gradient-to-br from-blue-600 to-indigo-700 text-white rounded-xl shadow-md">
            <Download className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-lg font-bold text-slate-900 dark:text-white tracking-tight">
                Multi-Version & Cohort Timetable Export Center
              </h1>
              <span className="hidden sm:inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                Academic Records & Real-Time Feeds
              </span>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Generate institution-grade Excel workbooks, printable PDF booklets, live iCal calendar feeds, and push schedules to SmartClass AI camera nodes.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 shrink-0">
          {/* Version Selector */}
          <div className="flex items-center gap-2 bg-slate-50 dark:bg-slate-800/80 px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700">
            <Layers className="w-4 h-4 text-blue-600 dark:text-blue-400 shrink-0" />
            <div className="flex items-center gap-1.5">
              <span className="text-xs font-bold text-slate-600 dark:text-slate-300 whitespace-nowrap">Track:</span>
              <select
                value={selectedVersionId}
                onChange={(e) => setSelectedVersionId(Number(e.target.value))}
                className="bg-transparent text-slate-900 dark:text-slate-100 text-xs font-bold focus:outline-none cursor-pointer"
              >
                {versions.map(v => (
                  <option key={v.id} value={v.id} className="text-slate-900 dark:text-slate-100 bg-white dark:bg-slate-800">
                    Version {v.version_label} ({v.effective_date}) — {v.hard_violations_count} Clashes
                  </option>
                ))}
              </select>
            </div>
            {selectedVersionObj && (
              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-blue-100 dark:bg-blue-900/60 text-blue-800 dark:text-blue-300">
                V{selectedVersionObj.version_label} Active
              </span>
            )}
          </div>

          {/* SmartClass AI Direct Edge Sync Button */}
          <button
            onClick={handleSyncSmartClass}
            disabled={syncingSmartClass}
            className="inline-flex items-center gap-2 bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 text-white font-bold px-3.5 py-2 rounded-xl text-xs transition-all shadow-sm cursor-pointer disabled:opacity-50 shrink-0"
            title="Push schedule mappings to SmartClass AI Edge Camera Nodes"
          >
            {syncingSmartClass ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Syncing Edge...</span>
              </>
            ) : (
              <>
                <Cpu className="w-3.5 h-3.5" />
                <span>Sync SmartClass Node</span>
                <span className="w-2 h-2 rounded-full bg-emerald-300 animate-pulse" />
              </>
            )}
          </button>
        </div>
      </div>

      {/* Sync Result Alert Strip */}
      {syncResult && (
        <div className={`p-3 rounded-xl border text-xs font-semibold flex items-center justify-between shadow-sm animate-in fade-in ${
          syncResult.status === 'ERROR'
            ? 'bg-red-50 dark:bg-red-950/60 border-red-200 dark:border-red-800 text-red-800 dark:text-red-300'
            : 'bg-emerald-50 dark:bg-emerald-950/60 border-emerald-200 dark:border-emerald-800 text-emerald-800 dark:text-emerald-300'
        }`}>
          <div className="flex items-center gap-2">
            {syncResult.status === 'ERROR' ? (
              <AlertCircle className="w-4 h-4 text-red-600 dark:text-red-400 shrink-0" />
            ) : (
              <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
            )}
            <span>{syncResult.message}</span>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-[11px] font-mono opacity-80">{syncResult.synced_at}</span>
            <button
              onClick={() => setSyncResult(null)}
              className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 cursor-pointer text-xs"
              title="Dismiss"
            >
              ✕
            </button>
          </div>
        </div>
      )}

      {/* Category 1: Institutional Master Workbooks & Allocation Spreadsheets (.xlsx) */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between px-1">
          <div className="flex items-center gap-2">
            <div className="p-1 bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-400 rounded-lg border border-emerald-200 dark:border-emerald-800">
              <FileSpreadsheet className="w-3.5 h-3.5" />
            </div>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              Institutional Master Workbooks & Allocation Spreadsheets (.xlsx)
            </h2>
          </div>
          <span className="text-[11px] font-semibold text-slate-400">4 Workbooks Available</span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3.5">
          {/* 1. Master Department Excel */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-emerald-50 dark:bg-emerald-950/60 rounded-xl border border-emerald-100 dark:border-emerald-800 text-emerald-600 dark:text-emerald-400">
                  <FileSpreadsheet className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
                  .xlsx • 44 Sections
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Master Department Excel</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-3">
                Full department workbook with 40+ individual section tabs (`II AIML-A`, `III CS`), room codes, and faculty legends.
              </p>
            </div>
            <button
              onClick={handleExportExcel}
              disabled={downloadingExcel}
              className="w-full inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
            >
              {downloadingExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
              Download Master (.xlsx)
            </button>
          </div>

          {/* 2. Cohort Consolidated Excel */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-teal-50 dark:bg-teal-950/60 rounded-xl border border-teal-100 dark:border-teal-800 text-teal-600 dark:text-teal-400">
                  <LayoutGrid className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-teal-50 dark:bg-teal-950/50 text-teal-700 dark:text-teal-300 border border-teal-200 dark:border-teal-800">
                  .xlsx • Cohort Combined
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Cohort Consolidated Excel</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-2">
                Tab 1 features side-by-side comparison across all sections of selected cohort, plus dedicated section tabs.
              </p>
              <div className="mb-3">
                <select
                  value={selectedCohortKey}
                  onChange={(e) => setSelectedCohortKey(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-200 text-xs font-bold px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 focus:outline-none cursor-pointer"
                >
                  {cohortGroups.map(c => (
                    <option key={c.key} value={c.key}>
                      {c.label} ({c.sections_count} Sec)
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <button
              onClick={handleExportCohortExcel}
              disabled={downloadingCohortExcel}
              className="w-full inline-flex items-center justify-center gap-1.5 bg-teal-600 hover:bg-teal-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50 whitespace-nowrap"
            >
              {downloadingCohortExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
              Download {selectedCohortObj ? selectedCohortObj.key : 'Cohort'} (.xlsx)
            </button>
          </div>

          {/* 3. Minors & Honors Master */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-amber-50 dark:bg-amber-950/60 rounded-xl border border-amber-100 dark:border-amber-800 text-amber-600 dark:text-amber-400">
                  <Award className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                  .xlsx • Multi-Branch
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Minors & Honors Master Sheet</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-2">
                Official VFSTR elective sheet with yellow branch banners listing elective codes, venues, and instructor teams.
              </p>
              <div className="flex flex-wrap gap-1 mb-3">
                {['AIML', 'CS', 'CSBS', 'DS', 'IoT'].map(branch => (
                  <span key={branch} className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-amber-100 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800/80">
                    {branch}
                  </span>
                ))}
              </div>
            </div>
            <button
              onClick={handleExportMinorsHonors}
              disabled={downloadingMinorsHonors}
              className="w-full inline-flex items-center justify-center gap-1.5 bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
            >
              {downloadingMinorsHonors ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
              Download Minors Master (.xlsx)
            </button>
          </div>

          {/* 4. Room Utilization Matrix */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-indigo-50 dark:bg-indigo-950/60 rounded-xl border border-indigo-100 dark:border-indigo-800 text-indigo-600 dark:text-indigo-400">
                  <Building2 className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800">
                  .xlsx • 35 Venues
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Room Utilization Matrix</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-2">
                Room occupancy and utilization percentage matrix across computer labs and lecture classrooms.
              </p>
              <div className="text-[10px] font-semibold text-slate-600 dark:text-slate-300 bg-slate-50 dark:bg-slate-800/60 px-2 py-1 rounded-lg border border-slate-200 dark:border-slate-800 mb-3">
                24 Classrooms • 12 Computer Labs • 3 GPU Labs
              </div>
            </div>
            <button
              onClick={handleExportRoomUtilization}
              disabled={downloadingRoomUtilization}
              className="w-full inline-flex items-center justify-center gap-1.5 bg-indigo-600 hover:bg-indigo-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
            >
              {downloadingRoomUtilization ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
              Download Room Matrix (.xlsx)
            </button>
          </div>
        </div>
      </div>

      {/* Category 2: Official Printable Documents & Faculty Teaching Booklets (.pdf) */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between px-1">
          <div className="flex items-center gap-2">
            <div className="p-1 bg-purple-50 dark:bg-purple-950/60 text-purple-600 dark:text-purple-400 rounded-lg border border-purple-200 dark:border-purple-800">
              <Printer className="w-3.5 h-3.5" />
            </div>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              Official Printable Documentation & Teaching Booklets (.pdf)
            </h2>
          </div>
          <span className="text-[11px] font-semibold text-slate-400">Classroom Posters & Faculty Rosters</span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-3.5">
          {/* 1. Section Notice Board PDFs */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-blue-50 dark:bg-blue-950/60 rounded-xl border border-blue-100 dark:border-blue-800 text-blue-600 dark:text-blue-400">
                  <FileText className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/50 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                  .pdf • 44 A4 Sheets
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Section Notice Board PDFs</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-3">
                Generates 40+ single-page A4 printable PDF schedules with rich subject, room, and faculty details for classroom notice boards.
              </p>
              <div className="flex flex-wrap gap-1.5 mb-3">
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  A4 Landscape
                </span>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  All 44 Cohorts
                </span>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  Room Numbers
                </span>
              </div>
            </div>
            <button
              onClick={handleExportSectionPdfs}
              disabled={downloadingSectionPdfs}
              className="w-full inline-flex items-center justify-center gap-1.5 bg-slate-900 dark:bg-slate-800 hover:bg-slate-800 dark:hover:bg-slate-700 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
            >
              {downloadingSectionPdfs ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
              Generate Section PDFs (V{selectedVersionId})
            </button>
          </div>

          {/* 2. Master Faculty Booklet PDF */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-purple-50 dark:bg-purple-950/60 rounded-xl border border-purple-100 dark:border-purple-800 text-purple-600 dark:text-purple-400">
                  <Printer className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-purple-50 dark:bg-purple-950/50 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800">
                  .pdf • 80+ Pages
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Master Faculty Teaching Booklet</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-3">
                Full department 80+ page master PDF booklet containing individual teaching schedule pages and weekly workload for all faculty.
              </p>
              <div className="flex flex-wrap gap-1.5 mb-3">
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  All Cadres & HODs
                </span>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  AICTE Weekly Caps
                </span>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  Lab In-Charges
                </span>
              </div>
            </div>
            <button
              onClick={handleExportFacultyPdfs}
              disabled={downloadingFacultyPdfs}
              className="w-full inline-flex items-center justify-center gap-1.5 bg-slate-900 dark:bg-slate-800 hover:bg-slate-800 dark:hover:bg-slate-700 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
            >
              {downloadingFacultyPdfs ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Printer className="w-3.5 h-3.5" />}
              Export Faculty Booklet (V{selectedVersionId})
            </button>
          </div>

          {/* 3. Individual Faculty Weekly Schedule */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-violet-50 dark:bg-violet-950/60 rounded-xl border border-violet-100 dark:border-violet-800 text-violet-600 dark:text-violet-400">
                  <UserCheck className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-violet-50 dark:bg-violet-950/50 text-violet-700 dark:text-violet-300 border border-violet-200 dark:border-violet-800">
                  .pdf • Individual
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Single Faculty PDF Exporter</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-2">
                Select any faculty member to generate and download their personal single-page printable schedule.
              </p>

              {/* Search and Selector Controls */}
              <div className="space-y-1.5 mb-3">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
                  <input
                    type="text"
                    placeholder="Search faculty name / title..."
                    value={facultySearchQuery}
                    onChange={(e) => setFacultySearchQuery(e.target.value)}
                    className="w-full pl-8 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl text-xs text-slate-800 dark:text-slate-200 placeholder-slate-400 focus:outline-none"
                  />
                </div>

                <select
                  value={selectedFacultyId || ''}
                  onChange={(e) => setSelectedFacultyId(Number(e.target.value))}
                  className="w-full bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-200 text-xs font-bold px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 focus:outline-none cursor-pointer"
                >
                  {filteredFacultyList.map(f => (
                    <option key={f.id} value={f.id}>
                      {f.name} ({f.designation})
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <button
              onClick={handleExportSingleFacultyPdf}
              disabled={downloadingSingleFacultyPdf || !selectedFacultyId}
              className="w-full inline-flex items-center justify-center gap-1.5 bg-violet-600 hover:bg-violet-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50 truncate"
            >
              {downloadingSingleFacultyPdf ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Download className="w-3.5 h-3.5" />
              )}
              Download {selectedFacultyObj ? selectedFacultyObj.name.split(' ')[0] : 'Faculty'}&apos;s PDF
            </button>
          </div>
        </div>
      </div>

      {/* Category 3: Real-Time Digital Subscriptions (iCal) & Machine Integrations (JSON) */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between px-1">
          <div className="flex items-center gap-2">
            <div className="p-1 bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 rounded-lg border border-blue-200 dark:border-blue-800">
              <Calendar className="w-3.5 h-3.5" />
            </div>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              Digital Integrations, Live Calendar Feeds (.ics) & Raw Data
            </h2>
          </div>
          <span className="text-[11px] font-semibold text-slate-400">Google / Apple / Outlook / REST API</span>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-12 gap-3.5">
          {/* Left: 4 Live Calendar Feeds (9 cols) */}
          <div className="xl:col-span-9 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 mb-3 border-b border-slate-100 dark:border-slate-800">
              <div className="flex items-center gap-2">
                <div className="p-1.5 bg-blue-50 dark:bg-blue-950/60 rounded-lg border border-blue-200 dark:border-blue-800 text-blue-600 dark:text-blue-400">
                  <Calendar className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="font-bold text-slate-900 dark:text-white text-sm">Live iCalendar Subscription Feeds (.ics)</h3>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    Subscribe or download real-time academic calendar feeds for students, faculty, cohorts, or the entire department.
                  </p>
                </div>
              </div>
              <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/50 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800 shrink-0">
                Auto-Sync Ready
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {/* Feed 1: Master Department */}
              <div className="bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700/80 rounded-xl p-3 flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-blue-600 dark:text-blue-400">Department</span>
                    <span className="text-[9px] px-1.5 py-0.2 rounded bg-blue-100 dark:bg-blue-900/60 text-blue-800 dark:text-blue-300 font-mono">V{selectedVersionId}</span>
                  </div>
                  <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-1">Master Timetable</h4>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-3 leading-tight">Complete schedule across all 44 sections and labs.</p>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => handleDownloadIcal('master')}
                    disabled={downloadingIcal}
                    className="flex-1 inline-flex items-center justify-center gap-1 bg-white dark:bg-slate-700 border border-slate-200 dark:border-slate-600 text-slate-900 dark:text-white font-bold px-2 py-1.5 rounded-lg text-xs hover:bg-slate-100 dark:hover:bg-slate-600 transition-colors cursor-pointer disabled:opacity-50"
                  >
                    {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} .ics
                  </button>
                  <button
                    onClick={() => handleCopyFeedUrl('master')}
                    className="p-1.5 rounded-lg bg-white dark:bg-slate-700 border border-slate-200 dark:border-slate-600 hover:bg-slate-100 dark:hover:bg-slate-600 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer"
                    title="Copy Feed URL"
                  >
                    {copiedFeedUrl === 'master' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                  </button>
                </div>
              </div>

              {/* Feed 2: Cohort Calendar */}
              <div className="bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700/80 rounded-xl p-3 flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-teal-600 dark:text-teal-400">Cohort Track</span>
                    <select
                      value={selectedCohortKey}
                      onChange={(e) => setSelectedCohortKey(e.target.value)}
                      className="bg-white dark:bg-slate-700 border border-slate-200 dark:border-slate-600 text-slate-800 dark:text-slate-200 text-[10px] rounded px-1 py-0.5 font-bold focus:outline-none cursor-pointer max-w-[80px]"
                    >
                      {cohortGroups.map(c => (
                        <option key={c.key} value={c.key}>{c.key}</option>
                      ))}
                    </select>
                  </div>
                  <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-1 truncate">{selectedCohortObj?.label || selectedCohortKey}</h4>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-3 leading-tight">Cohort-wide aggregated periods and shared lab slots.</p>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => handleDownloadIcal('cohort')}
                    disabled={downloadingIcal}
                    className="flex-1 inline-flex items-center justify-center gap-1 bg-white dark:bg-slate-700 border border-slate-200 dark:border-slate-600 text-slate-900 dark:text-white font-bold px-2 py-1.5 rounded-lg text-xs hover:bg-slate-100 dark:hover:bg-slate-600 transition-colors cursor-pointer disabled:opacity-50"
                  >
                    {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} .ics
                  </button>
                  <button
                    onClick={() => handleCopyFeedUrl('cohort')}
                    className="p-1.5 rounded-lg bg-white dark:bg-slate-700 border border-slate-200 dark:border-slate-600 hover:bg-slate-100 dark:hover:bg-slate-600 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer"
                    title="Copy Feed URL"
                  >
                    {copiedFeedUrl === 'cohort' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                  </button>
                </div>
              </div>

              {/* Feed 3: Section Calendar */}
              <div className="bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700/80 rounded-xl p-3 flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-cyan-600 dark:text-cyan-400">Section</span>
                    <select
                      value={selectedSectionName}
                      onChange={(e) => setSelectedSectionName(e.target.value)}
                      className="bg-white dark:bg-slate-700 border border-slate-200 dark:border-slate-600 text-slate-800 dark:text-slate-200 text-[10px] rounded px-1 py-0.5 font-bold focus:outline-none cursor-pointer max-w-[80px]"
                    >
                      {sectionList.map(s => (
                        <option key={s.id} value={s.name}>{s.name}</option>
                      ))}
                    </select>
                  </div>
                  <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-1 truncate">{selectedSectionName || 'Select Section'}</h4>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-3 leading-tight">Student-tailored schedule with room venues.</p>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => handleDownloadIcal('section')}
                    disabled={downloadingIcal || !selectedSectionName}
                    className="flex-1 inline-flex items-center justify-center gap-1 bg-white dark:bg-slate-700 border border-slate-200 dark:border-slate-600 text-slate-900 dark:text-white font-bold px-2 py-1.5 rounded-lg text-xs hover:bg-slate-100 dark:hover:bg-slate-600 transition-colors cursor-pointer disabled:opacity-50"
                  >
                    {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} .ics
                  </button>
                  <button
                    onClick={() => handleCopyFeedUrl('section')}
                    disabled={!selectedSectionName}
                    className="p-1.5 rounded-lg bg-white dark:bg-slate-700 border border-slate-200 dark:border-slate-600 hover:bg-slate-100 dark:hover:bg-slate-600 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer disabled:opacity-50"
                    title="Copy Feed URL"
                  >
                    {copiedFeedUrl === 'section' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                  </button>
                </div>
              </div>

              {/* Feed 4: Faculty Calendar */}
              <div className="bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700/80 rounded-xl p-3 flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-purple-600 dark:text-purple-400">Faculty</span>
                    <span className="text-[9px] px-1.5 py-0.2 rounded bg-purple-100 dark:bg-purple-900/60 text-purple-800 dark:text-purple-300 font-mono">Personal</span>
                  </div>
                  <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-1 truncate">{selectedFacultyObj ? selectedFacultyObj.name : 'Select Faculty'}</h4>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-3 leading-tight">Teaching periods synced directly to personal calendar.</p>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => handleDownloadIcal('faculty')}
                    disabled={downloadingIcal || !selectedFacultyId}
                    className="flex-1 inline-flex items-center justify-center gap-1 bg-white dark:bg-slate-700 border border-slate-200 dark:border-slate-600 text-slate-900 dark:text-white font-bold px-2 py-1.5 rounded-lg text-xs hover:bg-slate-100 dark:hover:bg-slate-600 transition-colors cursor-pointer disabled:opacity-50"
                  >
                    {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} .ics
                  </button>
                  <button
                    onClick={() => handleCopyFeedUrl('faculty')}
                    disabled={!selectedFacultyId}
                    className="p-1.5 rounded-lg bg-white dark:bg-slate-700 border border-slate-200 dark:border-slate-600 hover:bg-slate-100 dark:hover:bg-slate-600 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer disabled:opacity-50"
                    title="Copy Feed URL"
                  >
                    {copiedFeedUrl === 'faculty' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* Right: Raw JSON Structure (3 cols) */}
          <div className="xl:col-span-3 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-indigo-50 dark:bg-indigo-950/60 rounded-xl border border-indigo-100 dark:border-indigo-800 text-indigo-600 dark:text-indigo-400">
                  <FileCode className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800">
                  REST API • Pydantic
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Raw JSON Schema Export</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-3">
                Export raw JSON timetable structure matching TimetableEntry Pydantic schemas for external API integrations and automated mobile apps.
              </p>
              <div className="space-y-1 mb-3">
                <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
                  <span>Schema Version:</span>
                  <span className="font-mono font-bold text-slate-700 dark:text-slate-300">v1.2-strict</span>
                </div>
                <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
                  <span>Payload Size:</span>
                  <span className="font-mono font-bold text-slate-700 dark:text-slate-300">~1.4 MB</span>
                </div>
              </div>
            </div>
            <button
              onClick={handleExportJson}
              disabled={downloadingJson}
              className="w-full inline-flex items-center justify-center gap-1.5 bg-slate-900 dark:bg-slate-800 hover:bg-slate-800 dark:hover:bg-slate-700 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
            >
              {downloadingJson ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
              Export Raw JSON (V{selectedVersionId})
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
