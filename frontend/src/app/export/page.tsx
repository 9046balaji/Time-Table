'use client';

import React, { useState, useEffect, useMemo } from 'react';
import { getSavedState, saveState, saveActiveVersion, getActiveVersion } from '@/lib/persistence';
import {
  Download,
  FileSpreadsheet,
  FileText,
  Printer,
  Cpu,
  CheckCircle2,
  Loader2,
  UserCheck,
  Layers,
  LayoutGrid,
  Award,
  Building2,
  Search,
  AlertCircle,
  Calendar,
  Copy,
  Check,
  GraduationCap,
  DoorOpen,
  BookOpen,
  ExternalLink,
  Laptop,
  Globe,
  Share2,
  X,
  Zap,
  Code2
} from 'lucide-react';
import { timetableApi, getApiBaseUrl } from '@/lib/api';
import { Faculty, Section, Room } from '@/lib/types';

export default function ExportPage() {
  // Global & Operation State
  const [syncResult, setSyncResult] = useState<any>(null);
  const [copiedFeedUrl, setCopiedFeedUrl] = useState<string | null>(null);
  const [copiedWebcalUrl, setCopiedWebcalUrl] = useState<string | null>(null);
  const [activeCalendarModal, setActiveCalendarModal] = useState<{
    type: 'master' | 'cohort' | 'section' | 'faculty';
    title: string;
    subtitle: string;
  } | null>(null);
  const [syncingSmartClass, setSyncingSmartClass] = useState(false);
  const [versions, setVersions] = useState<any[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState<number | undefined>(undefined);

  // Active Category Tab: 'all' | 'sections' | 'years' | 'faculty' | 'rooms' | 'calendar' | 'developer'
  // 'all' is moved to first position by default
  const [activeTab, setActiveTab] = useState<string>(() => {
    return getSavedState('vfstr_export_tab', '', 'all');
  });

  // Entities State
  const [cohortGroups, setCohortGroups] = useState<any[]>([]);
  const [selectedCohortKey, setSelectedCohortKey] = useState<string>('');

  const [sectionList, setSectionList] = useState<Section[]>([]);
  const [selectedSectionName, setSelectedSectionName] = useState<string>('');
  const [sectionSearchQuery, setSectionSearchQuery] = useState('');

  const [facultyList, setFacultyList] = useState<Faculty[]>([]);
  const [selectedFacultyId, setSelectedFacultyId] = useState<number | null>(null);
  const [facultySearchQuery, setFacultySearchQuery] = useState('');

  const [roomList, setRoomList] = useState<Room[]>([]);
  const [selectedRoomCode, setSelectedRoomCode] = useState<string>('');
  const [roomSearchQuery, setRoomSearchQuery] = useState('');

  const [selectedYear, setSelectedYear] = useState<'YEAR_2' | 'YEAR_3' | 'YEAR_4'>('YEAR_2');

  // Loading States
  const [downloadingMasterExcel, setDownloadingMasterExcel] = useState(false);
  const [downloadingAllSectionsPdf, setDownloadingAllSectionsPdf] = useState(false);
  const [downloadingSingleSectionPdf, setDownloadingSingleSectionPdf] = useState(false);
  const [downloadingSingleSectionExcel, setDownloadingSingleSectionExcel] = useState(false);

  const [downloadingYearPdf, setDownloadingYearPdf] = useState(false);
  const [downloadingYearExcel, setDownloadingYearExcel] = useState(false);

  const [downloadingCohortExcel, setDownloadingCohortExcel] = useState(false);
  const [downloadingCohortPdf, setDownloadingCohortPdf] = useState(false);
  const [downloadingMinorsHonors, setDownloadingMinorsHonors] = useState(false);

  const [downloadingAllFacultyPdf, setDownloadingAllFacultyPdf] = useState(false);
  const [downloadingAllFacultyExcel, setDownloadingAllFacultyExcel] = useState(false);
  const [downloadingSingleFacultyPdf, setDownloadingSingleFacultyPdf] = useState(false);
  const [downloadingSingleFacultyExcel, setDownloadingSingleFacultyExcel] = useState(false);

  const [downloadingAllRoomsPdf, setDownloadingAllRoomsPdf] = useState(false);
  const [downloadingAllRoomsExcel, setDownloadingAllRoomsExcel] = useState(false);
  const [downloadingRoomUtilization, setDownloadingRoomUtilization] = useState(false);
  const [downloadingSingleRoomPdf, setDownloadingSingleRoomPdf] = useState(false);
  const [downloadingSingleRoomExcel, setDownloadingSingleRoomExcel] = useState(false);

  const [downloadingIcal, setDownloadingIcal] = useState(false);
  const [downloadingJson, setDownloadingJson] = useState(false);

  // Initialize Data
  useEffect(() => {
    timetableApi.getVersions()
      .then(res => {
        const vList = Array.isArray(res.data) ? res.data : [];
        // Sort newest first
        const sortedVList = [...vList].sort((a: any, b: any) => {
          if (a.is_active && !b.is_active) return -1;
          if (!a.is_active && b.is_active) return 1;
          return b.id - a.id;
        });
        setVersions(sortedVList);
        if (sortedVList.length > 0) {
          const savedVer = getActiveVersion();
          const matched = savedVer ? sortedVList.find((v: any) => String(v.id) === String(savedVer)) : null;
          const activeVer = matched ? matched.id : sortedVList[0].id;
          setSelectedVersionId(activeVer);
          saveActiveVersion(activeVer);
        }
      })
      .catch(() => {
        setVersions([]);
      });

    timetableApi.getCohortGroups()
      .then(res => {
        const groups = Array.isArray(res.data) ? res.data : [];
        setCohortGroups(groups);
        if (groups.length > 0) {
          const savedCohort = getSavedState('vfstr_selected_cohort', 'cohort', '');
          const matched = savedCohort ? groups.find((c: any) => c.key === savedCohort) : null;
          const activeKey = matched ? matched.key : groups[0].key;
          setSelectedCohortKey(activeKey);
          saveState('vfstr_selected_cohort', activeKey, 'cohort');
        }
      })
      .catch(() => setCohortGroups([]));

    timetableApi.getFaculty()
      .then(res => {
        const facs = Array.isArray(res.data) ? res.data : [];
        setFacultyList(facs as Faculty[]);
        if (facs.length > 0) {
          const savedFacId = getSavedState('vfstr_selected_faculty_id', 'faculty_id', '');
          const matched = savedFacId ? facs.find((f: any) => String(f.id) === String(savedFacId)) : null;
          const activeId = matched ? matched.id : facs[0].id;
          setSelectedFacultyId(activeId);
          saveState('vfstr_selected_faculty_id', String(activeId), 'faculty_id');
        }
      })
      .catch(() => setFacultyList([]));

    timetableApi.getSections()
      .then(res => {
        const secs = Array.isArray(res.data) ? res.data : (res.data?.items || []);
        setSectionList(secs);
        if (secs.length > 0) {
          const savedSec = getSavedState('vfstr_selected_section', 'section', '');
          const matched = savedSec ? secs.find((s: any) => s.name === savedSec) : null;
          const activeName = matched ? matched.name : secs[0].name;
          setSelectedSectionName(activeName);
          saveState('vfstr_selected_section', activeName, 'section');
        }
      })
      .catch(() => setSectionList([]));

    timetableApi.getRooms()
      .then(res => {
        const rms = Array.isArray(res.data) ? res.data : [];
        setRoomList(rms);
        if (rms.length > 0) {
          const savedRoom = getSavedState('vfstr_selected_room_code', 'room_code', '');
          const matched = savedRoom ? rms.find((r: any) => r.code === savedRoom) : null;
          const activeCode = matched ? matched.code : rms[0].code;
          setSelectedRoomCode(activeCode);
          saveState('vfstr_selected_room_code', activeCode, 'room_code');
        }
      })
      .catch(() => setRoomList([]));
  }, []);

  const handleTabChange = (tabKey: string) => {
    setActiveTab(tabKey);
    saveState('vfstr_export_tab', tabKey);
  };

  // Filtered lists
  const filteredFacultyList = useMemo(() => {
    if (!facultySearchQuery) return facultyList;
    const q = facultySearchQuery.toLowerCase();
    return facultyList.filter(f => f.name.toLowerCase().includes(q) || (f.designation || '').toLowerCase().includes(q));
  }, [facultyList, facultySearchQuery]);

  const displaySections = useMemo(() => {
    const list = sectionList.map(s => s.name);
    if (!sectionSearchQuery) return list;
    const q = sectionSearchQuery.toLowerCase();
    return list.filter(s => s.toLowerCase().includes(q));
  }, [sectionList, sectionSearchQuery]);

  const displayRooms = useMemo(() => {
    const list = roomList.map(r => r.code);
    if (!roomSearchQuery) return list;
    const q = roomSearchQuery.toLowerCase();
    return list.filter(r => r.toLowerCase().includes(q));
  }, [roomList, roomSearchQuery]);

  const selectedFacultyObj = facultyList.find(f => f.id === selectedFacultyId);
  const selectedVersionObj = versions.find(v => v.id === selectedVersionId);
  const selectedCohortObj = cohortGroups.find(c => c.key === selectedCohortKey);

  // Safe file downloader with automatic blob cleanup
  const downloadBlobFile = (data: any, filename: string, mimeType: string) => {
    const blob = new Blob([data], { type: mimeType });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  };

  // --- Handlers: Master & Section ---
  const handleExportMasterExcel = async () => {
    setDownloadingMasterExcel(true);
    try {
      const response = await timetableApi.exportExcel(selectedVersionId);
      downloadBlobFile(response.data, `VFSTR_V${selectedVersionId}_Master_Department_Timetable.xlsx`, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Master Department Excel workbook (V${selectedVersionId}).`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to download Master Excel workbook.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingMasterExcel(false);
    }
  };

  const handleExportAllSectionsPdf = async () => {
    setDownloadingAllSectionsPdf(true);
    try {
      const response = await timetableApi.exportSectionPdfs(selectedVersionId);
      downloadBlobFile(response.data, `VFSTR_V${selectedVersionId}_All_Sections_Timetables.pdf`, 'application/pdf');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded 44-Page Section Notice Board PDF booklet (V${selectedVersionId}).`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to export Section PDFs.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingAllSectionsPdf(false);
    }
  };

  const handleExportSingleSectionPdf = async () => {
    if (!selectedSectionName) return;
    setDownloadingSingleSectionPdf(true);
    try {
      const res = await timetableApi.exportSingleSectionPdf(selectedSectionName, selectedVersionId);
      downloadBlobFile(res.data, `VFSTR_V${selectedVersionId}_Section_${selectedSectionName.replace(/\s+/g, '_')}.pdf`, 'application/pdf');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded PDF Timetable for Section ${selectedSectionName}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: `Failed to download PDF for section ${selectedSectionName}.`, synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingSingleSectionPdf(false);
    }
  };

  const handleExportSingleSectionExcel = async () => {
    if (!selectedSectionName) return;
    setDownloadingSingleSectionExcel(true);
    try {
      const res = await timetableApi.exportSingleSectionExcel(selectedSectionName, selectedVersionId);
      downloadBlobFile(res.data, `VFSTR_V${selectedVersionId}_Section_${selectedSectionName.replace(/\s+/g, '_')}.xlsx`, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Excel Timetable for Section ${selectedSectionName}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: `Failed to download Excel for section ${selectedSectionName}.`, synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingSingleSectionExcel(false);
    }
  };

  // --- Handlers: Year-Wise ---
  const handleExportYearPdf = async () => {
    setDownloadingYearPdf(true);
    const yrLabel = selectedYear === 'YEAR_2' ? '2nd_Year' : (selectedYear === 'YEAR_3' ? '3rd_Year' : '4th_Year');
    try {
      const res = await timetableApi.exportYearPdf(selectedYear, selectedVersionId);
      downloadBlobFile(res.data, `VFSTR_V${selectedVersionId}_${yrLabel}_Timetables.pdf`, 'application/pdf');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded ${yrLabel} Consolidated PDF Timetable Booklet.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: `Failed to download ${yrLabel} PDF.`, synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingYearPdf(false);
    }
  };

  const handleExportYearExcel = async () => {
    setDownloadingYearExcel(true);
    const yrLabel = selectedYear === 'YEAR_2' ? '2nd_Year' : (selectedYear === 'YEAR_3' ? '3rd_Year' : '4th_Year');
    try {
      const res = await timetableApi.exportYearExcel(selectedYear, selectedVersionId);
      downloadBlobFile(res.data, `VFSTR_V${selectedVersionId}_${yrLabel}_Master.xlsx`, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded ${yrLabel} Master Excel Workbook.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: `Failed to download ${yrLabel} Excel.`, synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingYearExcel(false);
    }
  };

  // --- Handlers: Cohort / Branch ---
  const handleExportCohortExcel = async () => {
    setDownloadingCohortExcel(true);
    try {
      const response = await timetableApi.exportCohortExcel(selectedCohortKey, selectedVersionId);
      downloadBlobFile(response.data, `VFSTR_V${selectedVersionId}_Cohort_${selectedCohortKey}_Timetable.xlsx`, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Cohort Consolidated Excel (${selectedCohortKey}) for Version V${selectedVersionId}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to download Cohort Excel workbook.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingCohortExcel(false);
    }
  };

  const handleExportCohortPdf = async () => {
    setDownloadingCohortPdf(true);
    try {
      const response = await timetableApi.exportCohortPdf(selectedCohortKey, selectedVersionId);
      downloadBlobFile(response.data, `VFSTR_V${selectedVersionId}_Cohort_${selectedCohortKey}_Timetable.pdf`, 'application/pdf');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Cohort PDF Book (${selectedCohortKey}) for Version V${selectedVersionId}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to download Cohort PDF.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingCohortPdf(false);
    }
  };

  const handleExportMinorsHonors = async () => {
    setDownloadingMinorsHonors(true);
    try {
      const response = await timetableApi.exportMinorsHonorsExcel(selectedVersionId);
      downloadBlobFile(response.data, `VFSTR_V${selectedVersionId}_Minors_Honors_Master.xlsx`, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Minors & Honors Department Master Allocation Sheet.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to download Minors & Honors Excel sheet.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingMinorsHonors(false);
    }
  };

  // --- Handlers: Faculty ---
  const handleExportAllFacultyPdf = async () => {
    setDownloadingAllFacultyPdf(true);
    try {
      const response = await timetableApi.exportFacultyPdfs(selectedVersionId);
      downloadBlobFile(response.data, `VFSTR_V${selectedVersionId}_All_Faculty_Booklet.pdf`, 'application/pdf');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded All Faculty Weekly Teaching PDF Booklet.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to export Faculty PDF booklet.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingAllFacultyPdf(false);
    }
  };

  const handleExportAllFacultyExcel = async () => {
    setDownloadingAllFacultyExcel(true);
    try {
      const response = await timetableApi.exportAllFacultyExcel(selectedVersionId);
      downloadBlobFile(response.data, `VFSTR_V${selectedVersionId}_All_Faculty_Schedules.xlsx`, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded All Faculty Workload Directory & Schedules Excel.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to export All Faculty Excel.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingAllFacultyExcel(false);
    }
  };

  const handleExportSingleFacultyPdf = async () => {
    if (!selectedFacultyId) return;
    setDownloadingSingleFacultyPdf(true);
    try {
      const response = await timetableApi.exportSingleFacultyPdf(selectedFacultyId, selectedVersionId);
      const facObj = facultyList.find(f => f.id === selectedFacultyId);
      const fnameClean = facObj?.name.replace(/[^a-zA-Z0-9]/g, '_') || `Faculty_${selectedFacultyId}`;
      downloadBlobFile(response.data, `VFSTR_V${selectedVersionId}_Schedule_${fnameClean}.pdf`, 'application/pdf');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded individual PDF schedule for ${facObj?.name || 'Faculty Member'}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to export individual faculty PDF.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingSingleFacultyPdf(false);
    }
  };

  const handleExportSingleFacultyExcel = async () => {
    if (!selectedFacultyId) return;
    setDownloadingSingleFacultyExcel(true);
    try {
      const response = await timetableApi.exportSingleFacultyExcel(selectedFacultyId, selectedVersionId);
      const facObj = facultyList.find(f => f.id === selectedFacultyId);
      const fnameClean = facObj?.name.replace(/[^a-zA-Z0-9]/g, '_') || `Faculty_${selectedFacultyId}`;
      downloadBlobFile(response.data, `VFSTR_V${selectedVersionId}_Schedule_${fnameClean}.xlsx`, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded individual Excel schedule for ${facObj?.name || 'Faculty Member'}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to export individual faculty Excel.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingSingleFacultyExcel(false);
    }
  };

  // --- Handlers: Rooms & Labs ---
  const handleExportAllRoomsPdf = async () => {
    setDownloadingAllRoomsPdf(true);
    try {
      const res = await timetableApi.exportAllRoomsPdf(selectedVersionId);
      downloadBlobFile(res.data, `VFSTR_V${selectedVersionId}_All_Rooms_Schedules.pdf`, 'application/pdf');
      setSyncResult({ status: 'SUCCESS', message: 'Downloaded All Venues Weekly Occupancy Schedule PDF.', synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to export All Rooms PDF.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingAllRoomsPdf(false);
    }
  };

  const handleExportAllRoomsExcel = async () => {
    setDownloadingAllRoomsExcel(true);
    try {
      const res = await timetableApi.exportAllRoomsExcel(selectedVersionId);
      downloadBlobFile(res.data, `VFSTR_V${selectedVersionId}_All_Rooms_Occupancy.xlsx`, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      setSyncResult({ status: 'SUCCESS', message: 'Downloaded All Venues Occupancy & Schedule Excel.', synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to export All Rooms Excel.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingAllRoomsExcel(false);
    }
  };

  const handleExportRoomUtilization = async () => {
    setDownloadingRoomUtilization(true);
    try {
      const response = await timetableApi.exportRoomUtilization(selectedVersionId);
      downloadBlobFile(response.data, `VFSTR_V${selectedVersionId}_Room_Utilization_Report.xlsx`, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Room Utilization Matrix for Version V${selectedVersionId}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to generate Room Utilization Report.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingRoomUtilization(false);
    }
  };

  const handleExportSingleRoomPdf = async () => {
    if (!selectedRoomCode) return;
    setDownloadingSingleRoomPdf(true);
    try {
      const res = await timetableApi.exportSingleRoomPdf(selectedRoomCode, selectedVersionId);
      downloadBlobFile(res.data, `VFSTR_V${selectedVersionId}_Room_${selectedRoomCode}_Schedule.pdf`, 'application/pdf');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded PDF Schedule for Room ${selectedRoomCode}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: `Failed to export PDF for Room ${selectedRoomCode}.`, synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingSingleRoomPdf(false);
    }
  };

  const handleExportSingleRoomExcel = async () => {
    if (!selectedRoomCode) return;
    setDownloadingSingleRoomExcel(true);
    try {
      const res = await timetableApi.exportSingleRoomExcel(selectedRoomCode, selectedVersionId);
      downloadBlobFile(res.data, `VFSTR_V${selectedVersionId}_Room_${selectedRoomCode}_Schedule.xlsx`, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Excel Schedule for Room ${selectedRoomCode}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: `Failed to export Excel for Room ${selectedRoomCode}.`, synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingSingleRoomExcel(false);
    }
  };

  // --- Handlers: Calendar Feeds & Edge Sync ---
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
        downloadBlobFile(res.data, filename, 'text/calendar;charset=utf-8');
        setSyncResult({ status: 'SUCCESS', message: `Downloaded iCalendar file (${filename}).`, synced_at: new Date().toLocaleTimeString() });
      }
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to download iCal file.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingIcal(false);
    }
  };

  const getFeedDetails = (type: 'master' | 'cohort' | 'section' | 'faculty') => {
    const base = getApiBaseUrl();
    let httpUrl = `${base}/api/v1/export/ical/master?version_id=${selectedVersionId}`;
    let title = `VFSTR ACSE Master Timetable (V${selectedVersionId})`;
    let subtitle = 'All 44 academic sections & laboratory sessions';

    if (type === 'cohort') {
      httpUrl = `${base}/api/v1/export/ical/cohort/${selectedCohortKey}?version_id=${selectedVersionId}`;
      title = `VFSTR ${selectedCohortObj?.label || selectedCohortKey} Timetable (V${selectedVersionId})`;
      subtitle = `Aggregated cohort schedule for ${selectedCohortObj?.label || selectedCohortKey}`;
    } else if (type === 'section') {
      const secName = selectedSectionName || 'II_AIML_A';
      httpUrl = `${base}/api/v1/export/ical/section/${encodeURIComponent(secName)}?version_id=${selectedVersionId}`;
      title = `VFSTR ${secName} Timetable`;
      subtitle = `Weekly recurring lectures and practical labs for ${secName}`;
    } else if (type === 'faculty') {
      const facId = selectedFacultyId || 1;
      const facObj = facultyList.find(f => f.id === facId);
      httpUrl = `${base}/api/v1/export/ical/faculty/${facId}?version_id=${selectedVersionId}`;
      title = `VFSTR Faculty Schedule: ${facObj?.name || 'Faculty'}`;
      subtitle = `${facObj?.designation || 'Faculty'} - Weekly Teaching & Venues`;
    }

    const webcalUrl = httpUrl.replace(/^https?:\/\//i, 'webcal://');
    const googleCalUrl = `https://calendar.google.com/calendar/render?cid=${encodeURIComponent(webcalUrl)}`;
    const outlookLiveUrl = `https://outlook.live.com/calendar/0/addfromweb?url=${encodeURIComponent(httpUrl)}&name=${encodeURIComponent(title)}`;
    const outlookOfficeUrl = `https://outlook.office.com/calendar/0/addfromweb?url=${encodeURIComponent(httpUrl)}&name=${encodeURIComponent(title)}`;

    return {
      httpUrl,
      webcalUrl,
      googleCalUrl,
      outlookLiveUrl,
      outlookOfficeUrl,
      title,
      subtitle,
    };
  };

  const handleCopyFeedUrl = (type: 'master' | 'cohort' | 'section' | 'faculty') => {
    const details = getFeedDetails(type);
    navigator.clipboard.writeText(details.httpUrl).then(() => {
      setCopiedFeedUrl(type);
      setTimeout(() => setCopiedFeedUrl(null), 3000);
      setSyncResult({ status: 'SUCCESS', message: `Copied calendar feed link to clipboard.`, synced_at: new Date().toLocaleTimeString() });
    });
  };

  const handleOpenGoogleCalendar = (type: 'master' | 'cohort' | 'section' | 'faculty') => {
    const details = getFeedDetails(type);
    window.open(details.googleCalUrl, '_blank', 'noopener,noreferrer');
  };

  const handleOpenAppleCalendar = (type: 'master' | 'cohort' | 'section' | 'faculty') => {
    const details = getFeedDetails(type);
    window.location.href = details.webcalUrl;
  };

  const handleOpenOutlook = (type: 'master' | 'cohort' | 'section' | 'faculty', isOffice: boolean = false) => {
    const details = getFeedDetails(type);
    const targetUrl = isOffice ? details.outlookOfficeUrl : details.outlookLiveUrl;
    window.open(targetUrl, '_blank', 'noopener,noreferrer');
  };

  const handleExportJson = async () => {
    setDownloadingJson(true);
    try {
      const res = await timetableApi.exportJson(selectedVersionId);
      const jsonStr = JSON.stringify(res.data, null, 2);
      downloadBlobFile(jsonStr, `VFSTR_V${selectedVersionId}_Master_Timetable.json`, 'application/json');
      setSyncResult({ status: 'SUCCESS', message: `Exported raw JSON structure for Version V${selectedVersionId}.`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to export JSON timetable structure.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingJson(false);
    }
  };

  const handleSyncSmartClass = async () => {
    setSyncingSmartClass(true);
    try {
      const res = await timetableApi.syncSmartClass();
      setSyncResult({ ...res.data, status: 'SUCCESS' });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to connect to SmartClass camera nodes.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setSyncingSmartClass(false);
    }
  };

  return (
    <div className="space-y-4 w-full max-w-full pb-10">
      {/* 1. TOP HEADER */}
      <div className="bg-white dark:bg-slate-900 px-4 py-3 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="p-2.5 bg-gradient-to-br from-blue-600 to-indigo-700 text-white rounded-xl shadow-xs shrink-0">
            <Download className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-base sm:text-lg font-bold text-slate-900 dark:text-white tracking-tight">
                Timetable Export Center
              </h1>
              <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                PDF • Excel • Calendar Sync
              </span>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Download complete timetables in PDF and Excel formats, or sync directly to Google Calendar, Apple Calendar, and Outlook.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          {/* Version Selector */}
          <div className="flex items-center gap-2 bg-slate-50 dark:bg-slate-800/80 px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700">
            <Layers className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
            <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">Version:</span>
            <select
              value={selectedVersionId ?? ''}
              onChange={(e) => {
                const vid = Number(e.target.value);
                setSelectedVersionId(vid);
                saveActiveVersion(vid);
              }}
              className="bg-transparent text-slate-900 dark:text-slate-100 text-xs font-bold focus:outline-none cursor-pointer pr-1"
            >
              {versions.map(v => (
                <option key={v.id} value={v.id} className="text-slate-900 dark:text-slate-100 bg-white dark:bg-slate-800">
                  Version {v.version_label} ({v.effective_date})
                </option>
              ))}
            </select>
            {selectedVersionObj && (
              <span className="text-[10px] font-extrabold px-1.5 py-0.2 rounded bg-blue-100 dark:bg-blue-900/60 text-blue-800 dark:text-blue-300">
                V{selectedVersionObj.version_label}
              </span>
            )}
          </div>

          {/* SmartClass Direct Sync */}
          <button
            onClick={handleSyncSmartClass}
            disabled={syncingSmartClass}
            className="inline-flex items-center gap-1.5 bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 text-white font-bold px-3 py-1.5 rounded-xl text-xs transition-all shadow-xs cursor-pointer disabled:opacity-50 shrink-0"
            title="Push schedule to SmartClass AI Camera Nodes"
          >
            {syncingSmartClass ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Syncing...</span>
              </>
            ) : (
              <>
                <Cpu className="w-3.5 h-3.5" />
                <span>Sync SmartClass</span>
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-300 animate-pulse" />
              </>
            )}
          </button>
        </div>
      </div>

      {/* Sync Alert Banner */}
      {syncResult && (
        <div className={`px-3.5 py-2 rounded-xl border text-xs font-medium flex items-center justify-between shadow-xs animate-in fade-in ${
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
          <div className="flex items-center gap-2.5 shrink-0">
            <span className="text-[11px] font-mono opacity-75">{syncResult.synced_at}</span>
            <button
              onClick={() => setSyncResult(null)}
              className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 cursor-pointer p-0.5"
              title="Dismiss"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}


      {/* 3. CATEGORY NAVIGATION TABS — 'ALL' MOVED TO FIRST! */}
      <div className="flex items-center justify-between gap-2 overflow-x-auto pb-1 border-b border-slate-200 dark:border-slate-800">
        <div className="flex items-center gap-1.5 shrink-0">
          {[
            { key: 'all', label: 'All Downloads', count: 'Full', icon: Layers },
            { key: 'sections', label: 'Sections', count: '44', icon: LayoutGrid },
            { key: 'years', label: 'Years & Streams', count: '3 Yrs', icon: GraduationCap },
            { key: 'faculty', label: 'Faculty', count: '80+', icon: UserCheck },
            { key: 'rooms', label: 'Rooms & Labs', count: '35', icon: DoorOpen },
            { key: 'calendar', label: 'Calendar Sync', count: 'Live', icon: Calendar },
            { key: 'developer', label: 'JSON Data', count: 'API', icon: Code2 },
          ].map(tab => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                onClick={() => handleTabChange(tab.key)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
                  isActive
                    ? 'bg-blue-600 text-white shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800/60'
                }`}
              >
                <Icon className={`w-3.5 h-3.5 ${isActive ? 'text-white' : 'text-slate-500'}`} />
                <span>{tab.label}</span>
                <span className={`text-[10px] px-1.5 py-0.2 rounded-full font-mono ${
                  isActive ? 'bg-white/20 text-white' : 'bg-slate-200/70 dark:bg-slate-800 text-slate-500 dark:text-slate-400'
                }`}>
                  {tab.count}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {/* 4. TAB CONTENTS */}

      {/* --- SECTION 1: ACADEMIC SECTIONS --- */}
      {(activeTab === 'sections' || activeTab === 'all') && (
        <div className="space-y-2.5">
          <div className="flex items-center justify-between px-1">
            <div className="flex items-center gap-2">
              <div className="p-1 bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 rounded-lg border border-blue-200 dark:border-blue-800">
                <LayoutGrid className="w-3.5 h-3.5" />
              </div>
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-800 dark:text-slate-200">
                Section Timetables
              </h2>
            </div>
            <span className="text-[11px] font-semibold text-slate-400">44 Student Sections</span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
            {/* Left: All Sections Consolidated (5 cols) */}
            <div className="lg:col-span-5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/50 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                    All 44 Sections
                  </span>
                  <BookOpen className="w-4 h-4 text-blue-500" />
                </div>
                <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">All Sections Timetable</h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-3">
                  Complete department timetable for all 44 sections across 2nd, 3rd, and 4th year.
                </p>
                <div className="flex flex-wrap gap-1.5 mb-4">
                  <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                    44 Sections
                  </span>
                  <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                    Printable Notice Board
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                <button
                  onClick={handleExportAllSectionsPdf}
                  disabled={downloadingAllSectionsPdf}
                  className="inline-flex items-center justify-center gap-1.5 bg-blue-600 hover:bg-blue-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50"
                >
                  {downloadingAllSectionsPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
                  Download PDF (.pdf)
                </button>

                <button
                  onClick={handleExportMasterExcel}
                  disabled={downloadingMasterExcel}
                  className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50"
                >
                  {downloadingMasterExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                  Download Excel (.xlsx)
                </button>
              </div>
            </div>

            {/* Right: Separate Single Section Exporter (7 cols) */}
            <div className="lg:col-span-7 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800">
                    Single Section
                  </span>
                  <div className="flex items-center gap-1 text-[11px] font-bold text-indigo-600 dark:text-indigo-400">
                    <span>Selected:</span>
                    <span className="px-1.5 py-0.2 bg-indigo-100 dark:bg-indigo-900/60 rounded font-mono text-[10px]">{selectedSectionName || 'None'}</span>
                  </div>
                </div>
                <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Single Section Timetable</h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-2.5">
                  Choose any section to download its weekly timetable or sync with your calendar.
                </p>

                {/* Section Search & Selector */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 mb-3">
                  <div className="relative">
                    <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
                    <input
                      type="text"
                      placeholder="Search section (e.g. II CSBS, III AIML A)..."
                      value={sectionSearchQuery}
                      onChange={(e) => setSectionSearchQuery(e.target.value)}
                      className="w-full pl-8 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl text-xs text-slate-800 dark:text-slate-200 placeholder-slate-400 focus:outline-none"
                    />
                  </div>

                  <select
                    value={selectedSectionName}
                    onChange={(e) => {
                      setSelectedSectionName(e.target.value);
                      saveState('vfstr_selected_section', e.target.value, 'section');
                    }}
                    className="w-full bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-200 text-xs font-bold px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 focus:outline-none cursor-pointer"
                  >
                    {displaySections.map(s => (
                      <option key={s} value={s}>
                        {s} Timetable
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                <button
                  onClick={handleExportSingleSectionPdf}
                  disabled={downloadingSingleSectionPdf || !selectedSectionName}
                  className="inline-flex items-center justify-center gap-1.5 bg-indigo-600 hover:bg-indigo-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50 truncate"
                >
                  {downloadingSingleSectionPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
                  Download PDF (.pdf)
                </button>

                <button
                  onClick={handleExportSingleSectionExcel}
                  disabled={downloadingSingleSectionExcel || !selectedSectionName}
                  className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50 truncate"
                >
                  {downloadingSingleSectionExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                  Download Excel (.xlsx)
                </button>

                <button
                  onClick={() => setActiveCalendarModal({
                    type: 'section',
                    title: `${selectedSectionName} Student Class Schedule`,
                    subtitle: `Weekly class schedule with classroom venues for ${selectedSectionName}.`
                  })}
                  disabled={!selectedSectionName}
                  className="inline-flex items-center justify-center gap-1.5 bg-slate-100 dark:bg-slate-800 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 hover:text-indigo-600 font-bold px-3 py-2 rounded-xl text-xs transition-colors cursor-pointer disabled:opacity-50"
                  title="Add this section to Google / Apple / Outlook Calendar"
                >
                  <Calendar className="w-3.5 h-3.5 text-indigo-500" />
                  Add to Calendar
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* --- SECTION 2: YEARS & BRANCH STREAMS --- */}
      {(activeTab === 'years' || activeTab === 'all') && (
        <div className="space-y-3">
          <div className="flex items-center justify-between px-1">
            <div className="flex items-center gap-2">
              <div className="p-1 bg-teal-50 dark:bg-teal-950/60 text-teal-600 dark:text-teal-400 rounded-lg border border-teal-200 dark:border-teal-800">
                <GraduationCap className="w-3.5 h-3.5" />
              </div>
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-800 dark:text-slate-200">
                Year &amp; Branch Stream Timetables
              </h2>
            </div>
            <span className="text-[11px] font-semibold text-slate-400">Year Levels &amp; Branch Streams</span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
            {/* Year-Wise Timetable Exporter (6 cols) */}
            <div className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-teal-50 dark:bg-teal-950/50 text-teal-700 dark:text-teal-300 border border-teal-200 dark:border-teal-800">
                    By Academic Year
                  </span>
                  <GraduationCap className="w-4 h-4 text-teal-500" />
                </div>
                <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Timetable by Year</h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-3">
                  Download consolidated timetable for a specific year level.
                </p>

                {/* Compact Year Toggle Buttons */}
                <div className="grid grid-cols-3 gap-2 mb-3">
                  {[
                    { key: 'YEAR_2', label: '2nd Year (B.Tech II)', count: '20 Sections' },
                    { key: 'YEAR_3', label: '3rd Year (B.Tech III)', count: '14 Sections' },
                    { key: 'YEAR_4', label: '4th Year (B.Tech IV)', count: '10 Sections' }
                  ].map(y => (
                    <button
                      key={y.key}
                      type="button"
                      onClick={() => setSelectedYear(y.key as any)}
                      className={`p-2 rounded-xl text-left border transition-all cursor-pointer ${
                        selectedYear === y.key
                          ? 'bg-teal-50 dark:bg-teal-950/60 border-teal-500 text-teal-800 dark:text-teal-200 shadow-xs'
                          : 'bg-slate-50 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
                      }`}
                    >
                      <div className="text-xs font-bold leading-tight">{y.label}</div>
                      <div className="text-[10px] opacity-75 mt-0.5">{y.count}</div>
                    </button>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                <button
                  onClick={handleExportYearPdf}
                  disabled={downloadingYearPdf}
                  className="inline-flex items-center justify-center gap-1.5 bg-teal-600 hover:bg-teal-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50"
                >
                  {downloadingYearPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
                  Download PDF (.pdf)
                </button>

                <button
                  onClick={handleExportYearExcel}
                  disabled={downloadingYearExcel}
                  className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50"
                >
                  {downloadingYearExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                  Download Excel (.xlsx)
                </button>
              </div>
            </div>

            {/* Branch / Cohort Exporter (6 cols) */}
            <div className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
                    By Branch Stream
                  </span>
                  <LayoutGrid className="w-4 h-4 text-emerald-500" />
                </div>
                <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Timetable by Branch Stream</h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-2.5">
                  Download schedules grouped by academic branch stream (e.g. AIML, CS &amp; DS, CSBS &amp; IoT).
                </p>

                {/* Cohort Selector */}
                <div className="mb-3">
                  <select
                    value={selectedCohortKey}
                    onChange={(e) => {
                      setSelectedCohortKey(e.target.value);
                      saveState('vfstr_selected_cohort', e.target.value, 'cohort');
                    }}
                    className="w-full bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-200 text-xs font-bold px-2.5 py-2 rounded-xl border border-slate-200 dark:border-slate-700 focus:outline-none cursor-pointer"
                  >
                    {cohortGroups.map(c => (
                      <option key={c.key} value={c.key}>
                        {c.label} ({c.sections_count} Sections)
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                <button
                  onClick={handleExportCohortPdf}
                  disabled={downloadingCohortPdf}
                  className="inline-flex items-center justify-center gap-1.5 bg-teal-600 hover:bg-teal-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50"
                >
                  {downloadingCohortPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
                  Download PDF (.pdf)
                </button>

                <button
                  onClick={handleExportCohortExcel}
                  disabled={downloadingCohortExcel}
                  className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50"
                >
                  {downloadingCohortExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                  Download Excel (.xlsx)
                </button>
              </div>
            </div>
          </div>

          {/* Minors & Honors Banner */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="p-2.5 bg-amber-50 dark:bg-amber-950/60 rounded-xl border border-amber-200 dark:border-amber-800 text-amber-600 dark:text-amber-400 shrink-0">
                <Award className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-bold text-slate-900 dark:text-white text-sm">Minors &amp; Honors Master Allocation</h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Official elective allocation matrix with branch banners, course codes, venues, and assigned professors.
                </p>
              </div>
            </div>

            <button
              onClick={handleExportMinorsHonors}
              disabled={downloadingMinorsHonors}
              className="inline-flex items-center justify-center gap-1.5 bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold px-4 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50 shrink-0"
            >
              {downloadingMinorsHonors ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
              Download Excel (.xlsx)
            </button>
          </div>
        </div>
      )}

      {/* --- SECTION 3: FACULTY SCHEDULES --- */}
      {(activeTab === 'faculty' || activeTab === 'all') && (
        <div className="space-y-2.5">
          <div className="flex items-center justify-between px-1">
            <div className="flex items-center gap-2">
              <div className="p-1 bg-purple-50 dark:bg-purple-950/60 text-purple-600 dark:text-purple-400 rounded-lg border border-purple-200 dark:border-purple-800">
                <UserCheck className="w-3.5 h-3.5" />
              </div>
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-800 dark:text-slate-200">
                Faculty Teaching Schedules
              </h2>
            </div>
            <span className="text-[11px] font-semibold text-slate-400">80+ Faculty Instructors</span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
            {/* Left: All Faculty Consolidated (5 cols) */}
            <div className="lg:col-span-5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-purple-50 dark:bg-purple-950/50 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800">
                    All Faculty
                  </span>
                  <Printer className="w-4 h-4 text-purple-500" />
                </div>
                <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">All Faculty Schedules</h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-3">
                  Department faculty teaching workload directory with AICTE hours and daily grids.
                </p>
                <div className="flex flex-wrap gap-1.5 mb-4">
                  <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                    80+ Faculty
                  </span>
                  <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                    AICTE Compliant
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                <button
                  onClick={handleExportAllFacultyPdf}
                  disabled={downloadingAllFacultyPdf}
                  className="inline-flex items-center justify-center gap-1.5 bg-purple-600 hover:bg-purple-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50"
                >
                  {downloadingAllFacultyPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Printer className="w-3.5 h-3.5" />}
                  Download PDF (.pdf)
                </button>

                <button
                  onClick={handleExportAllFacultyExcel}
                  disabled={downloadingAllFacultyExcel}
                  className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50"
                >
                  {downloadingAllFacultyExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                  Download Excel (.xlsx)
                </button>
              </div>
            </div>

            {/* Right: Separate Single Faculty Exporter (7 cols) */}
            <div className="lg:col-span-7 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-violet-50 dark:bg-violet-950/50 text-violet-700 dark:text-violet-300 border border-violet-200 dark:border-violet-800">
                    Single Faculty
                  </span>
                  {selectedFacultyObj && (
                    <div className="text-[11px] font-bold text-violet-600 dark:text-violet-400 truncate max-w-[200px]">
                      {selectedFacultyObj.name} ({selectedFacultyObj.designation || 'Faculty'})
                    </div>
                  )}
                </div>
                <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Single Faculty Schedule</h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-2.5">
                  Search and select any instructor to download their personal weekly schedule or sync to calendar.
                </p>

                {/* Faculty Search & Selector */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 mb-3">
                  <div className="relative">
                    <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
                    <input
                      type="text"
                      placeholder="Search faculty name (e.g. Dr. K. ...)..."
                      value={facultySearchQuery}
                      onChange={(e) => setFacultySearchQuery(e.target.value)}
                      className="w-full pl-8 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl text-xs text-slate-800 dark:text-slate-200 placeholder-slate-400 focus:outline-none"
                    />
                  </div>

                  <select
                    value={selectedFacultyId || ''}
                    onChange={(e) => {
                      const id = Number(e.target.value);
                      setSelectedFacultyId(id);
                      saveState('vfstr_selected_faculty_id', String(id), 'faculty_id');
                    }}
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

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                <button
                  onClick={handleExportSingleFacultyPdf}
                  disabled={downloadingSingleFacultyPdf || !selectedFacultyId}
                  className="inline-flex items-center justify-center gap-1.5 bg-violet-600 hover:bg-violet-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50 truncate"
                >
                  {downloadingSingleFacultyPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
                  Download PDF (.pdf)
                </button>

                <button
                  onClick={handleExportSingleFacultyExcel}
                  disabled={downloadingSingleFacultyExcel || !selectedFacultyId}
                  className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50 truncate"
                >
                  {downloadingSingleFacultyExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                  Download Excel (.xlsx)
                </button>

                <button
                  onClick={() => setActiveCalendarModal({
                    type: 'faculty',
                    title: `${selectedFacultyObj?.name || 'Faculty'} Weekly Schedule`,
                    subtitle: `Teaching timetable and room assignments for ${selectedFacultyObj?.name || 'Faculty'}.`
                  })}
                  disabled={!selectedFacultyId}
                  className="inline-flex items-center justify-center gap-1.5 bg-slate-100 dark:bg-slate-800 hover:bg-violet-50 dark:hover:bg-violet-950/60 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 hover:text-violet-600 font-bold px-3 py-2 rounded-xl text-xs transition-colors cursor-pointer disabled:opacity-50"
                  title="Add this faculty schedule to Google / Apple / Outlook Calendar"
                >
                  <Calendar className="w-3.5 h-3.5 text-violet-500" />
                  Add to Calendar
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* --- SECTION 4: ROOMS & LABORATORIES --- */}
      {(activeTab === 'rooms' || activeTab === 'all') && (
        <div className="space-y-2.5">
          <div className="flex items-center justify-between px-1">
            <div className="flex items-center gap-2">
              <div className="p-1 bg-amber-50 dark:bg-amber-950/60 text-amber-600 dark:text-amber-400 rounded-lg border border-amber-200 dark:border-amber-800">
                <DoorOpen className="w-3.5 h-3.5" />
              </div>
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-800 dark:text-slate-200">
                Room &amp; Lab Occupancy
              </h2>
            </div>
            <span className="text-[11px] font-semibold text-slate-400">35 Venues (24 Classrooms • 12 Computer Labs • 3 GPU Labs)</span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
            {/* Left: All Rooms Consolidated (5 cols) */}
            <div className="lg:col-span-5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                    All Venues
                  </span>
                  <Building2 className="w-4 h-4 text-amber-500" />
                </div>
                <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">All Rooms &amp; Labs Occupancy</h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-3">
                  Occupancy schedules and utilization breakdown across classrooms, computer labs, and GPU facilities.
                </p>
                <div className="flex flex-wrap gap-1.5 mb-4">
                  <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                    24 Classrooms
                  </span>
                  <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                    12 Labs
                  </span>
                  <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                    3 GPU Labs
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                <button
                  onClick={handleExportAllRoomsPdf}
                  disabled={downloadingAllRoomsPdf}
                  className="inline-flex items-center justify-center gap-1 bg-amber-600 hover:bg-amber-500 text-white font-bold px-2 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50"
                >
                  {downloadingAllRoomsPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Printer className="w-3.5 h-3.5" />}
                  All Rooms PDF
                </button>

                <button
                  onClick={handleExportAllRoomsExcel}
                  disabled={downloadingAllRoomsExcel}
                  className="inline-flex items-center justify-center gap-1 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-2 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50"
                >
                  {downloadingAllRoomsExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                  All Rooms Excel
                </button>

                <button
                  onClick={handleExportRoomUtilization}
                  disabled={downloadingRoomUtilization}
                  className="inline-flex items-center justify-center gap-1 bg-indigo-600 hover:bg-indigo-500 text-white font-bold px-2 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50"
                  title="Export Room Utilization Matrix Report"
                >
                  {downloadingRoomUtilization ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Building2 className="w-3.5 h-3.5" />}
                  Utilization Matrix
                </button>
              </div>
            </div>

            {/* Right: Separate Single Room Exporter (7 cols) */}
            <div className="lg:col-span-7 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                    Single Room
                  </span>
                  <div className="text-[11px] font-bold text-amber-700 dark:text-amber-400">
                    Selected: <span className="px-1.5 py-0.2 bg-amber-100 dark:bg-amber-900/60 rounded font-mono text-[10px]">{selectedRoomCode || 'None'}</span>
                  </div>
                </div>
                <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Single Room / Lab Schedule</h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-2.5">
                  Select any classroom or laboratory to download its weekly occupancy schedule.
                </p>

                {/* Room Search & Selector */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 mb-3">
                  <div className="relative">
                    <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
                    <input
                      type="text"
                      placeholder="Search room (e.g. 601, AFTF-12)..."
                      value={roomSearchQuery}
                      onChange={(e) => setRoomSearchQuery(e.target.value)}
                      className="w-full pl-8 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl text-xs text-slate-800 dark:text-slate-200 placeholder-slate-400 focus:outline-none"
                    />
                  </div>

                  <select
                    value={selectedRoomCode}
                    onChange={(e) => {
                      setSelectedRoomCode(e.target.value);
                      saveState('vfstr_selected_room_code', e.target.value, 'room_code');
                    }}
                    className="w-full bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-200 text-xs font-bold px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 focus:outline-none cursor-pointer"
                  >
                    {displayRooms.map(r => (
                      <option key={r} value={r}>
                        Room / Lab {r} Occupancy
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                <button
                  onClick={handleExportSingleRoomPdf}
                  disabled={downloadingSingleRoomPdf || !selectedRoomCode}
                  className="inline-flex items-center justify-center gap-1.5 bg-amber-600 hover:bg-amber-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50 truncate"
                >
                  {downloadingSingleRoomPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
                  Download PDF (.pdf)
                </button>

                <button
                  onClick={handleExportSingleRoomExcel}
                  disabled={downloadingSingleRoomExcel || !selectedRoomCode}
                  className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-xs cursor-pointer disabled:opacity-50 truncate"
                >
                  {downloadingSingleRoomExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                  Download Excel (.xlsx)
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* --- SECTION 5: CALENDAR SYNC (GOOGLE, APPLE, OUTLOOK) --- */}
      {(activeTab === 'calendar' || activeTab === 'all') && (
        <div className="space-y-3">
          <div className="flex items-center justify-between px-1">
            <div className="flex items-center gap-2">
              <div className="p-1 bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 rounded-lg border border-blue-200 dark:border-blue-800">
                <Calendar className="w-3.5 h-3.5" />
              </div>
              <div>
                <h2 className="text-xs font-bold uppercase tracking-wider text-slate-800 dark:text-slate-200">
                  Calendar Sync (Google, Apple, Outlook)
                </h2>
              </div>
            </div>
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" /> Live Auto-Sync
            </span>
          </div>

          {/* Simple Guide Banner */}
          <div className="bg-blue-50/70 dark:bg-blue-950/30 border border-blue-200 dark:border-blue-800/60 rounded-xl px-3.5 py-2.5 text-xs text-blue-950 dark:text-blue-200 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Globe className="w-4 h-4 text-blue-600 shrink-0" />
              <span className="text-[11px] text-slate-700 dark:text-slate-300">
                <strong>1-Click Calendar Sync:</strong> Add your timetable directly to Google Calendar, Apple Calendar (iOS / Mac), or Microsoft Outlook. You can also download offline <code className="bg-white/80 dark:bg-slate-900/80 px-1 py-0.5 rounded font-mono text-[10px]">.ics</code> files.
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {/* Feed 1: Master Department */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-3.5 shadow-xs flex flex-col justify-between hover:border-blue-300 dark:hover:border-blue-700 transition-all">
              <div>
                <div className="flex items-center justify-between mb-1">
                  <span className="text-[9px] font-bold uppercase tracking-wider text-blue-600 dark:text-blue-400">Department Master</span>
                  <span className="text-[9px] px-1.5 py-0.2 rounded bg-blue-100 dark:bg-blue-900/60 text-blue-800 dark:text-blue-300 font-mono">V{selectedVersionId}</span>
                </div>
                <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-0.5">Department Calendar</h4>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-2 leading-tight">All 44 sections for administrators &amp; committee.</p>
              </div>

              <div className="space-y-1.5 pt-2 border-t border-slate-100 dark:border-slate-800/80">
                <button
                  onClick={() => setActiveCalendarModal({
                    type: 'master',
                    title: `Master Department Timetable (V${selectedVersionId})`,
                    subtitle: 'Full academic schedule across all 44 sections and laboratory rooms.'
                  })}
                  className="w-full inline-flex items-center justify-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white font-bold px-2.5 py-1.5 rounded-xl text-xs transition-all shadow-xs cursor-pointer"
                >
                  <Share2 className="w-3.5 h-3.5" /> 1-Click Connect
                </button>

                <div className="grid grid-cols-3 gap-1">
                  <button
                    onClick={() => handleOpenGoogleCalendar('master')}
                    className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-blue-50 dark:hover:bg-blue-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-blue-600 font-bold py-1 rounded-lg text-[10px] cursor-pointer"
                    title="Add directly to Google Calendar"
                  >
                    Google
                  </button>
                  <button
                    onClick={() => handleOpenAppleCalendar('master')}
                    className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 font-bold py-1 rounded-lg text-[10px] cursor-pointer"
                    title="Open in Apple Calendar"
                  >
                    Apple
                  </button>
                  <button
                    onClick={() => handleOpenOutlook('master')}
                    className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-indigo-600 font-bold py-1 rounded-lg text-[10px] cursor-pointer"
                    title="Add to Outlook"
                  >
                    Outlook
                  </button>
                </div>

                <div className="flex items-center gap-1">
                  <button
                    onClick={() => handleDownloadIcal('master')}
                    disabled={downloadingIcal}
                    className="flex-1 inline-flex items-center justify-center gap-1 bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 font-bold py-1 rounded-lg text-[10px] hover:bg-slate-200 dark:hover:bg-slate-700 cursor-pointer disabled:opacity-50"
                  >
                    {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} .ics
                  </button>
                  <button
                    onClick={() => handleCopyFeedUrl('master')}
                    className="p-1 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 cursor-pointer"
                    title="Copy URL"
                  >
                    {copiedFeedUrl === 'master' ? <Check className="w-3 h-3 text-emerald-500" /> : <Copy className="w-3 h-3" />}
                  </button>
                </div>
              </div>
            </div>

            {/* Feed 2: Branch Stream */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-3.5 shadow-xs flex flex-col justify-between hover:border-teal-300 dark:hover:border-teal-700 transition-all">
              <div>
                <div className="flex items-center justify-between mb-1">
                  <span className="text-[9px] font-bold uppercase tracking-wider text-teal-600 dark:text-teal-400">Branch Stream</span>
                  <span className="text-[9px] px-1.5 py-0.2 rounded bg-teal-100 dark:bg-teal-900/60 text-teal-800 dark:text-teal-300 font-mono">Stream</span>
                </div>
                <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-0.5 truncate">{selectedCohortObj?.label || selectedCohortKey}</h4>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-2 leading-tight">Shared branch electives &amp; core labs.</p>
              </div>

              <div className="space-y-1.5 pt-2 border-t border-slate-100 dark:border-slate-800/80">
                <button
                  onClick={() => setActiveCalendarModal({
                    type: 'cohort',
                    title: `${selectedCohortObj?.label || selectedCohortKey} Cohort Timetable`,
                    subtitle: 'Aggregated academic timetable for selected cohort group.'
                  })}
                  className="w-full inline-flex items-center justify-center gap-1.5 bg-teal-600 hover:bg-teal-700 text-white font-bold px-2.5 py-1.5 rounded-xl text-xs transition-all shadow-xs cursor-pointer"
                >
                  <Share2 className="w-3.5 h-3.5" /> 1-Click Connect
                </button>

                <div className="grid grid-cols-3 gap-1">
                  <button
                    onClick={() => handleOpenGoogleCalendar('cohort')}
                    className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-teal-50 dark:hover:bg-teal-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-teal-600 font-bold py-1 rounded-lg text-[10px] cursor-pointer"
                  >
                    Google
                  </button>
                  <button
                    onClick={() => handleOpenAppleCalendar('cohort')}
                    className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 font-bold py-1 rounded-lg text-[10px] cursor-pointer"
                  >
                    Apple
                  </button>
                  <button
                    onClick={() => handleOpenOutlook('cohort')}
                    className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-indigo-600 font-bold py-1 rounded-lg text-[10px] cursor-pointer"
                  >
                    Outlook
                  </button>
                </div>

                <div className="flex items-center gap-1">
                  <button
                    onClick={() => handleDownloadIcal('cohort')}
                    disabled={downloadingIcal}
                    className="flex-1 inline-flex items-center justify-center gap-1 bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 font-bold py-1 rounded-lg text-[10px] hover:bg-slate-200 dark:hover:bg-slate-700 cursor-pointer disabled:opacity-50"
                  >
                    {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} .ics
                  </button>
                  <button
                    onClick={() => handleCopyFeedUrl('cohort')}
                    className="p-1 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 cursor-pointer"
                  >
                    {copiedFeedUrl === 'cohort' ? <Check className="w-3 h-3 text-emerald-500" /> : <Copy className="w-3 h-3" />}
                  </button>
                </div>
              </div>
            </div>

            {/* Feed 3: Student Section */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-3.5 shadow-xs flex flex-col justify-between hover:border-indigo-300 dark:hover:border-indigo-700 transition-all">
              <div>
                <div className="flex items-center justify-between mb-1">
                  <span className="text-[9px] font-bold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">Section Feed</span>
                  <span className="text-[9px] px-1.5 py-0.2 rounded bg-indigo-100 dark:bg-indigo-900/60 text-indigo-800 dark:text-indigo-300 font-mono truncate max-w-[85px]">{selectedSectionName}</span>
                </div>
                <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-0.5 truncate">{selectedSectionName} Schedule</h4>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-2 leading-tight">Student-tailored schedule with room numbers.</p>
              </div>

              <div className="space-y-1.5 pt-2 border-t border-slate-100 dark:border-slate-800/80">
                <button
                  onClick={() => setActiveCalendarModal({
                    type: 'section',
                    title: `${selectedSectionName} Student Class Schedule`,
                    subtitle: `Weekly class schedule with classroom venues for ${selectedSectionName}.`
                  })}
                  className="w-full inline-flex items-center justify-center gap-1.5 bg-indigo-600 hover:bg-indigo-700 text-white font-bold px-2.5 py-1.5 rounded-xl text-xs transition-all shadow-xs cursor-pointer"
                >
                  <Share2 className="w-3.5 h-3.5" /> 1-Click Connect
                </button>

                <div className="grid grid-cols-3 gap-1">
                  <button
                    onClick={() => handleOpenGoogleCalendar('section')}
                    className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-indigo-600 font-bold py-1 rounded-lg text-[10px] cursor-pointer"
                  >
                    Google
                  </button>
                  <button
                    onClick={() => handleOpenAppleCalendar('section')}
                    className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 font-bold py-1 rounded-lg text-[10px] cursor-pointer"
                  >
                    Apple
                  </button>
                  <button
                    onClick={() => handleOpenOutlook('section')}
                    className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-indigo-600 font-bold py-1 rounded-lg text-[10px] cursor-pointer"
                  >
                    Outlook
                  </button>
                </div>

                <div className="flex items-center gap-1">
                  <button
                    onClick={() => handleDownloadIcal('section')}
                    disabled={downloadingIcal}
                    className="flex-1 inline-flex items-center justify-center gap-1 bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 font-bold py-1 rounded-lg text-[10px] hover:bg-slate-200 dark:hover:bg-slate-700 cursor-pointer disabled:opacity-50"
                  >
                    {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} .ics
                  </button>
                  <button
                    onClick={() => handleCopyFeedUrl('section')}
                    className="p-1 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 cursor-pointer"
                  >
                    {copiedFeedUrl === 'section' ? <Check className="w-3 h-3 text-emerald-500" /> : <Copy className="w-3 h-3" />}
                  </button>
                </div>
              </div>
            </div>

            {/* Feed 4: Faculty Schedule */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-3.5 shadow-xs flex flex-col justify-between hover:border-purple-300 dark:hover:border-purple-700 transition-all">
              <div>
                <div className="flex items-center justify-between mb-1">
                  <span className="text-[9px] font-bold uppercase tracking-wider text-purple-600 dark:text-purple-400">Faculty Schedule</span>
                  <span className="text-[9px] px-1.5 py-0.2 rounded bg-purple-100 dark:bg-purple-900/60 text-purple-800 dark:text-purple-300 font-mono">Personal</span>
                </div>
                <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-0.5 truncate">{selectedFacultyObj?.name || 'Selected Faculty'}</h4>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-2 leading-tight">Teaching periods &amp; assigned venues.</p>
              </div>

              <div className="space-y-1.5 pt-2 border-t border-slate-100 dark:border-slate-800/80">
                <button
                  onClick={() => setActiveCalendarModal({
                    type: 'faculty',
                    title: `${selectedFacultyObj?.name || 'Faculty'} Weekly Schedule`,
                    subtitle: `Teaching timetable and room assignments for ${selectedFacultyObj?.name || 'Faculty'}.`
                  })}
                  className="w-full inline-flex items-center justify-center gap-1.5 bg-purple-600 hover:bg-purple-700 text-white font-bold px-2.5 py-1.5 rounded-xl text-xs transition-all shadow-xs cursor-pointer"
                >
                  <Share2 className="w-3.5 h-3.5" /> 1-Click Connect
                </button>

                <div className="grid grid-cols-3 gap-1">
                  <button
                    onClick={() => handleOpenGoogleCalendar('faculty')}
                    className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-purple-50 dark:hover:bg-purple-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-purple-600 font-bold py-1 rounded-lg text-[10px] cursor-pointer"
                  >
                    Google
                  </button>
                  <button
                    onClick={() => handleOpenAppleCalendar('faculty')}
                    className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 font-bold py-1 rounded-lg text-[10px] cursor-pointer"
                  >
                    Apple
                  </button>
                  <button
                    onClick={() => handleOpenOutlook('faculty')}
                    className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-indigo-600 font-bold py-1 rounded-lg text-[10px] cursor-pointer"
                  >
                    Outlook
                  </button>
                </div>

                <div className="flex items-center gap-1">
                  <button
                    onClick={() => handleDownloadIcal('faculty')}
                    disabled={downloadingIcal}
                    className="flex-1 inline-flex items-center justify-center gap-1 bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 font-bold py-1 rounded-lg text-[10px] hover:bg-slate-200 dark:hover:bg-slate-700 cursor-pointer disabled:opacity-50"
                  >
                    {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} .ics
                  </button>
                  <button
                    onClick={() => handleCopyFeedUrl('faculty')}
                    className="p-1 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 cursor-pointer"
                  >
                    {copiedFeedUrl === 'faculty' ? <Check className="w-3 h-3 text-emerald-500" /> : <Copy className="w-3 h-3" />}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* --- SECTION 6: RAW JSON DATA --- */}
      {(activeTab === 'developer' || activeTab === 'all') && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <Code2 className="w-4 h-4 text-slate-600 dark:text-slate-400" />
              <h4 className="font-bold text-xs text-slate-900 dark:text-white">Raw JSON Data (For ERP &amp; Integrations)</h4>
              <span className="text-[10px] font-mono px-1.5 py-0.2 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                GET /api/v1/export/json
              </span>
            </div>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Download the complete JSON data of Version V{selectedVersionId} for integration with university ERP, mobile applications, or attendance systems.
            </p>
          </div>
          <button
            onClick={handleExportJson}
            disabled={downloadingJson}
            className="inline-flex items-center gap-1.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-200 font-bold px-3 py-1.5 rounded-xl text-xs transition-colors cursor-pointer disabled:opacity-50 shrink-0"
          >
            {downloadingJson ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
            Download JSON (.json)
          </button>
        </div>
      )}

      {/* 5. ADD TO CALENDAR MODAL */}
      {activeCalendarModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-200">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl p-5 max-w-lg w-full shadow-2xl space-y-4 animate-in zoom-in-95 duration-200">
            {/* Modal Header */}
            <div className="flex items-start justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-3">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-gradient-to-br from-blue-600 to-indigo-600 text-white rounded-xl shadow-xs">
                  <Calendar className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-bold text-sm text-slate-900 dark:text-white">
                    Add to Calendar
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {activeCalendarModal.title}
                  </p>
                </div>
              </div>
              <button
                onClick={() => setActiveCalendarModal(null)}
                className="p-1.5 rounded-xl text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                title="Close"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* 1-Click Launch Options */}
            <div className="space-y-2">
              <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                1-Click Calendar Add
              </div>

              <div className="grid grid-cols-2 gap-2">
                <button
                  onClick={() => {
                    handleOpenGoogleCalendar(activeCalendarModal.type);
                    setActiveCalendarModal(null);
                  }}
                  className="flex items-center justify-between p-2.5 rounded-xl border border-blue-200 dark:border-blue-900/60 bg-blue-50/60 dark:bg-blue-950/40 hover:bg-blue-100 dark:hover:bg-blue-900/50 transition-all text-left cursor-pointer group"
                >
                  <div className="flex items-center gap-2.5">
                    <div className="w-7 h-7 rounded-lg bg-white dark:bg-slate-800 shadow-2xs border border-blue-200/60 dark:border-blue-800 flex items-center justify-center text-blue-600 font-extrabold text-sm">
                      G
                    </div>
                    <div>
                      <div className="font-bold text-xs text-slate-900 dark:text-white group-hover:text-blue-600">Google Calendar</div>
                      <div className="text-[9px] text-slate-500 dark:text-slate-400">Web &amp; Android</div>
                    </div>
                  </div>
                  <ExternalLink className="w-3.5 h-3.5 text-blue-500 opacity-70 group-hover:opacity-100" />
                </button>

                <button
                  onClick={() => {
                    handleOpenAppleCalendar(activeCalendarModal.type);
                    setActiveCalendarModal(null);
                  }}
                  className="flex items-center justify-between p-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/80 dark:bg-slate-800/60 hover:bg-slate-100 dark:hover:bg-slate-800 transition-all text-left cursor-pointer group"
                >
                  <div className="flex items-center gap-2.5">
                    <div className="w-7 h-7 rounded-lg bg-white dark:bg-slate-800 shadow-2xs border border-slate-200 dark:border-slate-700 flex items-center justify-center text-slate-900 dark:text-white">
                      <Laptop className="w-3.5 h-3.5" />
                    </div>
                    <div>
                      <div className="font-bold text-xs text-slate-900 dark:text-white">Apple Calendar</div>
                      <div className="text-[9px] text-slate-500 dark:text-slate-400">iPhone &amp; Mac</div>
                    </div>
                  </div>
                  <ExternalLink className="w-3.5 h-3.5 text-slate-500 opacity-70 group-hover:opacity-100" />
                </button>

                <button
                  onClick={() => {
                    handleOpenOutlook(activeCalendarModal.type, false);
                    setActiveCalendarModal(null);
                  }}
                  className="flex items-center justify-between p-2.5 rounded-xl border border-indigo-200 dark:border-indigo-900/60 bg-indigo-50/60 dark:bg-indigo-950/40 hover:bg-indigo-100 dark:hover:bg-indigo-900/50 transition-all text-left cursor-pointer group"
                >
                  <div className="flex items-center gap-2.5">
                    <div className="w-7 h-7 rounded-lg bg-white dark:bg-slate-800 shadow-2xs border border-indigo-200/60 dark:border-indigo-800 flex items-center justify-center text-indigo-600 font-extrabold text-sm">
                      O
                    </div>
                    <div>
                      <div className="font-bold text-xs text-slate-900 dark:text-white group-hover:text-indigo-600">Outlook Personal</div>
                      <div className="text-[9px] text-slate-500 dark:text-slate-400">Outlook.com / Live</div>
                    </div>
                  </div>
                  <ExternalLink className="w-3.5 h-3.5 text-indigo-500 opacity-70 group-hover:opacity-100" />
                </button>

                <button
                  onClick={() => {
                    handleOpenOutlook(activeCalendarModal.type, true);
                    setActiveCalendarModal(null);
                  }}
                  className="flex items-center justify-between p-2.5 rounded-xl border border-purple-200 dark:border-purple-900/60 bg-purple-50/60 dark:bg-purple-950/40 hover:bg-purple-100 dark:hover:bg-purple-900/50 transition-all text-left cursor-pointer group"
                >
                  <div className="flex items-center gap-2.5">
                    <div className="w-7 h-7 rounded-lg bg-white dark:bg-slate-800 shadow-2xs border border-purple-200/60 dark:border-purple-800 flex items-center justify-center text-purple-600 font-extrabold text-sm">
                      365
                    </div>
                    <div>
                      <div className="font-bold text-xs text-slate-900 dark:text-white group-hover:text-purple-600">Microsoft 365</div>
                      <div className="text-[9px] text-slate-500 dark:text-slate-400">University Account</div>
                    </div>
                  </div>
                  <ExternalLink className="w-3.5 h-3.5 text-purple-500 opacity-70 group-hover:opacity-100" />
                </button>
              </div>
            </div>

            {/* Offline .ics & Copy URL Rows */}
            <div className="space-y-2 pt-2 border-t border-slate-100 dark:border-slate-800">
              <button
                onClick={() => {
                  handleDownloadIcal(activeCalendarModal.type);
                }}
                disabled={downloadingIcal}
                className="w-full inline-flex items-center justify-center gap-1.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-900 dark:text-white font-bold py-2 rounded-xl text-xs transition-colors cursor-pointer"
              >
                {downloadingIcal ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5 text-emerald-600" />}
                Download Offline .ics File
              </button>

              <div className="space-y-1.5 bg-slate-50 dark:bg-slate-800/60 p-2.5 rounded-xl border border-slate-200 dark:border-slate-700/80">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-semibold text-slate-600 dark:text-slate-300">Subscription Link:</span>
                  <button
                    onClick={() => handleCopyFeedUrl(activeCalendarModal.type)}
                    className="inline-flex items-center gap-1 text-[11px] font-bold text-blue-600 dark:text-blue-400 hover:underline cursor-pointer"
                  >
                    {copiedFeedUrl === activeCalendarModal.type ? (
                      <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400">
                        <Check className="w-3 h-3" /> Copied!
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1">
                        <Copy className="w-3 h-3" /> Copy Link
                      </span>
                    )}
                  </button>
                </div>
                <div className="font-mono text-[10px] text-slate-500 dark:text-slate-400 bg-white dark:bg-slate-900 px-2 py-1 rounded-lg border border-slate-200 dark:border-slate-800 truncate select-all">
                  {getFeedDetails(activeCalendarModal.type).httpUrl}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
