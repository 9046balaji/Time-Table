'use client';

import React, { useState, useEffect, useMemo } from 'react';
import { getSavedState, saveState } from '@/lib/persistence';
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
  Building2,
  Search,
  AlertCircle,
  Calendar,
  Copy,
  Check,
  GraduationCap,
  DoorOpen,
  Info,
  Archive,
  BookOpen,
  ExternalLink,
  Smartphone,
  Laptop,
  Globe,
  Share2,
  X,
  ChevronRight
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
  const [selectedVersionId, setSelectedVersionId] = useState<number>(5);

  // Entities State
  const [cohortGroups, setCohortGroups] = useState<any[]>([]);
  const [selectedCohortKey, setSelectedCohortKey] = useState<string>('II_AIML');

  const [sectionList, setSectionList] = useState<Section[]>([]);
  const [selectedSectionName, setSelectedSectionName] = useState<string>('II CSBS');
  const [sectionSearchQuery, setSectionSearchQuery] = useState('');

  const [facultyList, setFacultyList] = useState<Faculty[]>([]);
  const [selectedFacultyId, setSelectedFacultyId] = useState<number | null>(null);
  const [facultySearchQuery, setFacultySearchQuery] = useState('');

  const [roomList, setRoomList] = useState<Room[]>([]);
  const [selectedRoomCode, setSelectedRoomCode] = useState<string>('601');
  const [roomSearchQuery, setRoomSearchQuery] = useState('');

  const [selectedYear, setSelectedYear] = useState<'YEAR_2' | 'YEAR_3' | 'YEAR_4'>('YEAR_2');

  // Loading States
  const [downloadingMasterExcel, setDownloadingMasterExcel] = useState(false);
  const [downloadingAllSectionsPdf, setDownloadingAllSectionsPdf] = useState(false);
  const [downloadingSectionsZip, setDownloadingSectionsZip] = useState(false);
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
        if (initial.length > 0) {
          const savedCohort = getSavedState('vfstr_selected_cohort', 'cohort', '');
          const matched = savedCohort ? initial.find((c: any) => c.key === savedCohort) : null;
          const activeKey = matched ? matched.key : initial[0].key;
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

  // Filtered lists
  const filteredFacultyList = useMemo(() => {
    if (!facultySearchQuery) return facultyList;
    const q = facultySearchQuery.toLowerCase();
    return facultyList.filter(f => f.name.toLowerCase().includes(q) || (f.designation || '').toLowerCase().includes(q));
  }, [facultyList, facultySearchQuery]);

  const displaySections = useMemo(() => {
    const list = sectionList.length > 0 ? sectionList.map(s => s.name) : [
      'II AIML-A', 'II AIML-B', 'II AIML-C', 'II AIML-D', 'II AIML-E', 'II AIML-F',
      'II AIML-G', 'II AIML-H', 'II AIML-I', 'II AIML-J', 'II AIML-K', 'II AIML-L',
      'II CS-A', 'II CS-B', 'II CSBS', 'II DS-A', 'II DS-B', 'II IOT', 'II BS(DS)', 'II MSC (DS)',
      'III AIML-A', 'III AIML-B', 'III AIML-C', 'III AIML-D', 'III AIML-E', 'III AIML-F', 'III AIML-G',
      'III CS', 'III CSBS', 'III DS-A', 'III DS-B', 'III IOT', 'III BS(DS)',
      'IV AIML-A', 'IV AIML-B', 'IV AIML-C', 'IV AIML-D', 'IV AIML-E', 'IV CS', 'IV - CSBS', 'IV DS'
    ];
    if (!sectionSearchQuery) return list;
    const q = sectionSearchQuery.toLowerCase();
    return list.filter(s => s.toLowerCase().includes(q));
  }, [sectionList, sectionSearchQuery]);

  const displayRooms = useMemo(() => {
    const list = roomList.length > 0 ? roomList.map(r => r.code) : [
      '601', '602', '603', '604', '605', '606', '607', '608', '609', '610',
      '611', '612', '613', '614', '615', '616', '617', '618', '619',
      'AFTF-12', 'AFTF-13', 'AFTF-14', 'AFF-09', 'AFF-10'
    ];
    if (!roomSearchQuery) return list;
    const q = roomSearchQuery.toLowerCase();
    return list.filter(r => r.toLowerCase().includes(q));
  }, [roomList, roomSearchQuery]);

  const selectedFacultyObj = facultyList.find(f => f.id === selectedFacultyId);
  const selectedVersionObj = versions.find(v => v.id === selectedVersionId);
  const selectedCohortObj = cohortGroups.find(c => c.key === selectedCohortKey);

  // Helper file downloader
  const downloadBlobFile = (data: any, filename: string, mimeType: string) => {
    const blob = new Blob([data], { type: mimeType });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  // --- Handlers: Master & Section ---
  const handleExportMasterExcel = async () => {
    setDownloadingMasterExcel(true);
    try {
      const response = await timetableApi.exportExcel(selectedVersionId);
      downloadBlobFile(response.data, `VFSTR_V${selectedVersionId}_Master_Department_Timetable.xlsx`, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Master Department Excel workbook for Version V${selectedVersionId}.`, synced_at: new Date().toLocaleTimeString() });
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

  const handleExportSectionsZip = async () => {
    setDownloadingSectionsZip(true);
    try {
      const res = await timetableApi.exportSectionPdfs(selectedVersionId);
      downloadBlobFile(res.data, `VFSTR_V${selectedVersionId}_Sections_Bundle.pdf`, 'application/pdf');
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Sections Bundle (V${selectedVersionId}).`, synced_at: new Date().toLocaleTimeString() });
    } catch (err) {
      setSyncResult({ status: 'ERROR', message: 'Failed to export Sections Bundle.', synced_at: new Date().toLocaleTimeString() });
    } finally {
      setDownloadingSectionsZip(false);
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
      setSyncResult({ status: 'SUCCESS', message: `Downloaded Master Faculty Weekly Teaching PDF Booklet.`, synced_at: new Date().toLocaleTimeString() });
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
        setSyncResult({ status: 'SUCCESS', message: `Downloaded iCalendar feed file (${filename}).`, synced_at: new Date().toLocaleTimeString() });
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

    // Webcal protocol for native calendar apps (macOS Calendar, iOS Calendar, Windows Calendar)
    const webcalUrl = httpUrl.replace(/^https?:\/\//i, 'webcal://');

    // Google Calendar direct web subscribe URL
    const googleCalUrl = `https://calendar.google.com/calendar/render?cid=${encodeURIComponent(webcalUrl)}`;

    // Outlook Web (Personal) direct webcal add link
    const outlookLiveUrl = `https://outlook.live.com/calendar/0/addfromweb?url=${encodeURIComponent(httpUrl)}&name=${encodeURIComponent(title)}`;

    // Microsoft 365 (Work / School) direct webcal add link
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
      setSyncResult({ status: 'SUCCESS', message: `Copied HTTPS calendar feed URL: ${details.httpUrl}`, synced_at: new Date().toLocaleTimeString() });
    });
  };

  const handleCopyWebcalUrl = (type: 'master' | 'cohort' | 'section' | 'faculty') => {
    const details = getFeedDetails(type);
    navigator.clipboard.writeText(details.webcalUrl).then(() => {
      setCopiedWebcalUrl(type);
      setTimeout(() => setCopiedWebcalUrl(null), 3000);
      setSyncResult({ status: 'SUCCESS', message: `Copied webcal:// subscription URL: ${details.webcalUrl}`, synced_at: new Date().toLocaleTimeString() });
    });
  };

  const handleOpenGoogleCalendar = (type: 'master' | 'cohort' | 'section' | 'faculty') => {
    const details = getFeedDetails(type);
    window.open(details.googleCalUrl, '_blank', 'noopener,noreferrer');
    setSyncResult({
      status: 'SUCCESS',
      message: `Opened Google Calendar to subscribe to "${details.title}".`,
      synced_at: new Date().toLocaleTimeString()
    });
  };

  const handleOpenAppleCalendar = (type: 'master' | 'cohort' | 'section' | 'faculty') => {
    const details = getFeedDetails(type);
    // Opening webcal:// triggers native calendar app (Apple Calendar on macOS/iOS or Outlook on Windows)
    window.location.href = details.webcalUrl;
    setSyncResult({
      status: 'SUCCESS',
      message: `Triggered native calendar subscription via webcal:// for "${details.title}".`,
      synced_at: new Date().toLocaleTimeString()
    });
  };

  const handleOpenOutlook = (type: 'master' | 'cohort' | 'section' | 'faculty', isOffice: boolean = false) => {
    const details = getFeedDetails(type);
    const targetUrl = isOffice ? details.outlookOfficeUrl : details.outlookLiveUrl;
    window.open(targetUrl, '_blank', 'noopener,noreferrer');
    setSyncResult({
      status: 'SUCCESS',
      message: `Opened Outlook (${isOffice ? 'Microsoft 365' : 'Outlook Web'}) to subscribe to "${details.title}".`,
      synced_at: new Date().toLocaleTimeString()
    });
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
    <div className="space-y-5 w-full max-w-full pb-12">
      {/* Top Unified Control Header */}
      <div className="bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm flex flex-col xl:flex-row xl:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="p-2.5 bg-gradient-to-br from-blue-600 to-indigo-700 text-white rounded-xl shadow-md">
            <Download className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-lg font-bold text-slate-900 dark:text-white tracking-tight">
                Multi-Version Timetable Download & Export Center
              </h1>
              <span className="hidden sm:inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                PDF & Excel Formats
              </span>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Download separate and batch schedules in both PDF and Excel formats across Sections, Academic Years, Branch Cohorts, Faculty, and Venues.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 shrink-0">
          {/* Version Selector */}
          <div className="flex items-center gap-2 bg-slate-50 dark:bg-slate-800/80 px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700">
            <Layers className="w-4 h-4 text-blue-600 dark:text-blue-400 shrink-0" />
            <div className="flex items-center gap-1.5">
              <span className="text-xs font-bold text-slate-600 dark:text-slate-300 whitespace-nowrap">Active Version:</span>
              <select
                value={selectedVersionId}
                onChange={(e) => setSelectedVersionId(Number(e.target.value))}
                className="bg-transparent text-slate-900 dark:text-slate-100 text-xs font-bold focus:outline-none cursor-pointer"
              >
                {versions.map(v => (
                  <option key={v.id} value={v.id} className="text-slate-900 dark:text-slate-100 bg-white dark:bg-slate-800">
                    Version {v.version_label} ({v.effective_date})
                  </option>
                ))}
              </select>
            </div>
            {selectedVersionObj && (
              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-blue-100 dark:bg-blue-900/60 text-blue-800 dark:text-blue-300">
                V{selectedVersionObj.version_label}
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

      {/* HUB 1: SECTIONS (ALL SECTIONS & SEPARATE INDIVIDUAL SECTIONS) */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between px-1">
          <div className="flex items-center gap-2">
            <div className="p-1 bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 rounded-lg border border-blue-200 dark:border-blue-800">
              <LayoutGrid className="w-3.5 h-3.5" />
            </div>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              Academic Sections Hub — All & Separate Individual Sections (.pdf & .xlsx)
            </h2>
          </div>
          <span className="text-[11px] font-semibold text-slate-400">44 Student Cohorts</span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3.5">
          {/* Left: Master / All Sections (6 cols) */}
          <div className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-blue-50 dark:bg-blue-950/60 rounded-xl border border-blue-100 dark:border-blue-800 text-blue-600 dark:text-blue-400">
                  <BookOpen className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/50 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                  Department-Wide • 44 Sections
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">All Sections Consolidated</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-3">
                Download the complete university timetable containing every section across Year 2, 3, and 4 in official printable PDF format or multi-sheet Excel.
              </p>
              <div className="flex flex-wrap gap-1.5 mb-4">
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  44 Sections Total
                </span>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  Stacked Master View
                </span>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  Faculty Legends Included
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
              <button
                onClick={handleExportAllSectionsPdf}
                disabled={downloadingAllSectionsPdf}
                className="inline-flex items-center justify-center gap-1.5 bg-blue-600 hover:bg-blue-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
              >
                {downloadingAllSectionsPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
                All Sections PDF (.pdf)
              </button>

              <button
                onClick={handleExportMasterExcel}
                disabled={downloadingMasterExcel}
                className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
              >
                {downloadingMasterExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                Master Dept Excel (.xlsx)
              </button>
            </div>
          </div>

          {/* Right: Separate Single Section Exporter (6 cols) */}
          <div className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-indigo-50 dark:bg-indigo-950/60 rounded-xl border border-indigo-100 dark:border-indigo-800 text-indigo-600 dark:text-indigo-400">
                  <LayoutGrid className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800">
                  Separate Single Section
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Separate Section Exporter (.pdf & .xlsx)</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-2">
                Select any individual section to download its dedicated weekly timetable in printable PDF or Excel format.
              </p>

              {/* Section Search & Selector */}
              <div className="space-y-1.5 mb-3">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
                  <input
                    type="text"
                    placeholder="Search section name (e.g. II CSBS, III AIML-A)..."
                    value={sectionSearchQuery}
                    onChange={(e) => setSectionSearchQuery(e.target.value)}
                    className="w-full pl-8 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl text-xs text-slate-800 dark:text-slate-200 placeholder-slate-400 focus:outline-none"
                  />
                </div>

                <select
                  value={selectedSectionName}
                  onChange={(e) => setSelectedSectionName(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-200 text-xs font-bold px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 focus:outline-none cursor-pointer"
                >
                  {displaySections.map(s => (
                    <option key={s} value={s}>
                      {s} Weekly Timetable
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
              <button
                onClick={handleExportSingleSectionPdf}
                disabled={downloadingSingleSectionPdf || !selectedSectionName}
                className="inline-flex items-center justify-center gap-1.5 bg-indigo-600 hover:bg-indigo-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50 truncate"
              >
                {downloadingSingleSectionPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
                Download {selectedSectionName} (.pdf)
              </button>

              <button
                onClick={handleExportSingleSectionExcel}
                disabled={downloadingSingleSectionExcel || !selectedSectionName}
                className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50 truncate"
              >
                {downloadingSingleSectionExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                Download {selectedSectionName} (.xlsx)
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* HUB 2: ACADEMIC YEARS & BRANCH COHORTS (BOTH PDF & EXCEL) */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between px-1">
          <div className="flex items-center gap-2">
            <div className="p-1 bg-teal-50 dark:bg-teal-950/60 text-teal-600 dark:text-teal-400 rounded-lg border border-teal-200 dark:border-teal-800">
              <GraduationCap className="w-3.5 h-3.5" />
            </div>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              Academic Year & Branch Cohort Hub (.pdf & .xlsx)
            </h2>
          </div>
          <span className="text-[11px] font-semibold text-slate-400">Year-Level & Branch Tracks</span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3.5">
          {/* Year-Wise Timetable Exporter (6 cols) */}
          <div className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-teal-50 dark:bg-teal-950/60 rounded-xl border border-teal-100 dark:border-teal-800 text-teal-600 dark:text-teal-400">
                  <GraduationCap className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-teal-50 dark:bg-teal-950/50 text-teal-700 dark:text-teal-300 border border-teal-200 dark:border-teal-800">
                  Year-Wise Grouping
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Academic Year Exporter</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-3">
                Download schedules partitioned by academic year level. Includes all sections of the chosen year with stacked master overview and individual tabs.
              </p>

              {/* Year Toggle Buttons */}
              <div className="grid grid-cols-3 gap-2 mb-4">
                {[
                  { key: 'YEAR_2', label: '2nd Year (B.Tech II)', count: '20 Sec' },
                  { key: 'YEAR_3', label: '3rd Year (B.Tech III)', count: '14 Sec' },
                  { key: 'YEAR_4', label: '4th Year (B.Tech IV)', count: '10 Sec' }
                ].map(y => (
                  <button
                    key={y.key}
                    type="button"
                    onClick={() => setSelectedYear(y.key as any)}
                    className={`p-2 rounded-xl text-left border transition-all cursor-pointer ${
                      selectedYear === y.key
                        ? 'bg-teal-50 dark:bg-teal-950/60 border-teal-500 text-teal-800 dark:text-teal-200 shadow-sm'
                        : 'bg-slate-50 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
                    }`}
                  >
                    <div className="text-xs font-bold leading-tight">{y.label}</div>
                    <div className="text-[10px] opacity-75 mt-0.5">{y.count}</div>
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
              <button
                onClick={handleExportYearPdf}
                disabled={downloadingYearPdf}
                className="inline-flex items-center justify-center gap-1.5 bg-teal-600 hover:bg-teal-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
              >
                {downloadingYearPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
                Download Year PDF (.pdf)
              </button>

              <button
                onClick={handleExportYearExcel}
                disabled={downloadingYearExcel}
                className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
              >
                {downloadingYearExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                Download Year Excel (.xlsx)
              </button>
            </div>
          </div>

          {/* Branch / Cohort Exporter (6 cols) */}
          <div className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-emerald-50 dark:bg-emerald-950/60 rounded-xl border border-emerald-100 dark:border-emerald-800 text-emerald-600 dark:text-emerald-400">
                  <LayoutGrid className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
                  Branch / Cohort
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Branch Cohort Exporter</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-2">
                Download schedules grouped by academic stream (e.g. AIML, CS & DS, CSBS & IOT, Special Programs) with joint cohort mappings.
              </p>

              {/* Cohort Selector */}
              <div className="mb-4">
                <select
                  value={selectedCohortKey}
                  onChange={(e) => setSelectedCohortKey(e.target.value)}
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

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
              <button
                onClick={handleExportCohortPdf}
                disabled={downloadingCohortPdf}
                className="inline-flex items-center justify-center gap-1.5 bg-teal-600 hover:bg-teal-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
              >
                {downloadingCohortPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
                Cohort PDF (.pdf)
              </button>

              <button
                onClick={handleExportCohortExcel}
                disabled={downloadingCohortExcel}
                className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
              >
                {downloadingCohortExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                Cohort Excel (.xlsx)
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* HUB 3: FACULTY SCHEDULES (ALL FACULTY & SEPARATE INDIVIDUAL FACULTY) */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between px-1">
          <div className="flex items-center gap-2">
            <div className="p-1 bg-purple-50 dark:bg-purple-950/60 text-purple-600 dark:text-purple-400 rounded-lg border border-purple-200 dark:border-purple-800">
              <UserCheck className="w-3.5 h-3.5" />
            </div>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              Faculty Teaching Hub — All Faculty & Separate Individual Schedules (.pdf & .xlsx)
            </h2>
          </div>
          <span className="text-[11px] font-semibold text-slate-400">80+ Faculty Instructors</span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3.5">
          {/* Left: All Faculty Consolidated (6 cols) */}
          <div className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-purple-50 dark:bg-purple-950/60 rounded-xl border border-purple-100 dark:border-purple-800 text-purple-600 dark:text-purple-400">
                  <Printer className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-purple-50 dark:bg-purple-950/50 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800">
                  All Faculty • Department-Wide
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">All Faculty Teaching Master</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-3">
                Full department faculty collection containing weekly assigned hours, AICTE caps, and daily teaching grids for every professor and lecturer.
              </p>
              <div className="flex flex-wrap gap-1.5 mb-4">
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  80+ Instructors
                </span>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  Weekly Assigned Workload
                </span>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  AICTE Compliance
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
              <button
                onClick={handleExportAllFacultyPdf}
                disabled={downloadingAllFacultyPdf}
                className="inline-flex items-center justify-center gap-1.5 bg-purple-600 hover:bg-purple-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
              >
                {downloadingAllFacultyPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Printer className="w-3.5 h-3.5" />}
                All Faculty PDF Booklet
              </button>

              <button
                onClick={handleExportAllFacultyExcel}
                disabled={downloadingAllFacultyExcel}
                className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
              >
                {downloadingAllFacultyExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                All Faculty Excel (.xlsx)
              </button>
            </div>
          </div>

          {/* Right: Separate Single Faculty Exporter (6 cols) */}
          <div className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-violet-50 dark:bg-violet-950/60 rounded-xl border border-violet-100 dark:border-violet-800 text-violet-600 dark:text-violet-400">
                  <UserCheck className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-violet-50 dark:bg-violet-950/50 text-violet-700 dark:text-violet-300 border border-violet-200 dark:border-violet-800">
                  Separate Individual Faculty
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Separate Faculty Schedule Exporter</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-2">
                Select any individual faculty member to generate and download their personal weekly schedule in PDF or Excel format.
              </p>

              {/* Faculty Search & Selector */}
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

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
              <button
                onClick={handleExportSingleFacultyPdf}
                disabled={downloadingSingleFacultyPdf || !selectedFacultyId}
                className="inline-flex items-center justify-center gap-1.5 bg-violet-600 hover:bg-violet-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50 truncate"
              >
                {downloadingSingleFacultyPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
                Download {selectedFacultyObj ? selectedFacultyObj.name.split(' ')[0] : 'Faculty'} (.pdf)
              </button>

              <button
                onClick={handleExportSingleFacultyExcel}
                disabled={downloadingSingleFacultyExcel || !selectedFacultyId}
                className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50 truncate"
              >
                {downloadingSingleFacultyExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                Download {selectedFacultyObj ? selectedFacultyObj.name.split(' ')[0] : 'Faculty'} (.xlsx)
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* HUB 4: ROOMS & LABS (ALL ROOMS & SEPARATE INDIVIDUAL ROOMS) */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between px-1">
          <div className="flex items-center gap-2">
            <div className="p-1 bg-amber-50 dark:bg-amber-950/60 text-amber-600 dark:text-amber-400 rounded-lg border border-amber-200 dark:border-amber-800">
              <DoorOpen className="w-3.5 h-3.5" />
            </div>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              Rooms & Laboratories Hub — All Venues & Separate Individual Rooms (.pdf & .xlsx)
            </h2>
          </div>
          <span className="text-[11px] font-semibold text-slate-400">35 Physical Venues (24 Classrooms • 12 Computer Labs • 3 GPU Labs)</span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3.5">
          {/* Left: All Rooms Consolidated (6 cols) */}
          <div className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-amber-50 dark:bg-amber-950/60 rounded-xl border border-amber-100 dark:border-amber-800 text-amber-600 dark:text-amber-400">
                  <Building2 className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                  All 35 Venues Master
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">All Rooms & Labs Master Overview</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-3">
                Complete venue occupancy timetable and utilization breakdown across classrooms, computer labs, and high-performance GPU facilities.
              </p>
              <div className="flex flex-wrap gap-1.5 mb-4">
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  24 Classrooms
                </span>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  12 Computer Labs
                </span>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  3 GPU Labs (AFTF-12..14)
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
              <button
                onClick={handleExportAllRoomsPdf}
                disabled={downloadingAllRoomsPdf}
                className="inline-flex items-center justify-center gap-1 bg-amber-600 hover:bg-amber-500 text-white font-bold px-2.5 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
              >
                {downloadingAllRoomsPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Printer className="w-3.5 h-3.5" />}
                All Rooms PDF
              </button>

              <button
                onClick={handleExportAllRoomsExcel}
                disabled={downloadingAllRoomsExcel}
                className="inline-flex items-center justify-center gap-1 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-2.5 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
              >
                {downloadingAllRoomsExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                All Rooms Excel
              </button>

              <button
                onClick={handleExportRoomUtilization}
                disabled={downloadingRoomUtilization}
                className="inline-flex items-center justify-center gap-1 bg-indigo-600 hover:bg-indigo-500 text-white font-bold px-2.5 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50"
              >
                {downloadingRoomUtilization ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Building2 className="w-3.5 h-3.5" />}
                Matrix (.xlsx)
              </button>
            </div>
          </div>

          {/* Right: Separate Single Room Exporter (6 cols) */}
          <div className="lg:col-span-6 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="p-2 bg-amber-50 dark:bg-amber-950/60 rounded-xl border border-amber-100 dark:border-amber-800 text-amber-600 dark:text-amber-400">
                  <DoorOpen className="w-4 h-4" />
                </div>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                  Separate Single Room / Lab
                </span>
              </div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm mb-1">Separate Room Exporter (.pdf & .xlsx)</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed mb-2">
                Select any classroom or laboratory to download its individual weekly schedule in printable PDF or Excel format.
              </p>

              {/* Room Search & Selector */}
              <div className="space-y-1.5 mb-3">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
                  <input
                    type="text"
                    placeholder="Search room code (e.g. 601, AFTF-12)..."
                    value={roomSearchQuery}
                    onChange={(e) => setRoomSearchQuery(e.target.value)}
                    className="w-full pl-8 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl text-xs text-slate-800 dark:text-slate-200 placeholder-slate-400 focus:outline-none"
                  />
                </div>

                <select
                  value={selectedRoomCode}
                  onChange={(e) => setSelectedRoomCode(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-200 text-xs font-bold px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 focus:outline-none cursor-pointer"
                >
                  {displayRooms.map(r => (
                    <option key={r} value={r}>
                      Room / Lab {r} Occupancy Schedule
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
              <button
                onClick={handleExportSingleRoomPdf}
                disabled={downloadingSingleRoomPdf || !selectedRoomCode}
                className="inline-flex items-center justify-center gap-1.5 bg-amber-600 hover:bg-amber-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50 truncate"
              >
                {downloadingSingleRoomPdf ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
                Download Room {selectedRoomCode} (.pdf)
              </button>

              <button
                onClick={handleExportSingleRoomExcel}
                disabled={downloadingSingleRoomExcel || !selectedRoomCode}
                className="inline-flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-bold px-3 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50 truncate"
              >
                {downloadingSingleRoomExcel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSpreadsheet className="w-3.5 h-3.5" />}
                Download Room {selectedRoomCode} (.xlsx)
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* SPECIAL PROGRAMS: MINORS & HONORS MASTER */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="p-2.5 bg-amber-50 dark:bg-amber-950/60 rounded-xl border border-amber-200 dark:border-amber-800 text-amber-600 dark:text-amber-400">
            <Award className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-bold text-slate-900 dark:text-white text-sm">Minors & Honors Department Master Allocation Sheet</h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Official VFSTR elective master sheet featuring bright yellow branch banners (AIML, CS, CSBS, DS, IoT) listing elective courses, venues, and assigned professors.
            </p>
          </div>
        </div>

        <button
          onClick={handleExportMinorsHonors}
          disabled={downloadingMinorsHonors}
          className="inline-flex items-center justify-center gap-1.5 bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold px-4 py-2 rounded-xl text-xs transition-colors shadow-sm cursor-pointer disabled:opacity-50 shrink-0"
        >
          {downloadingMinorsHonors ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
          Download Minors & Honors Master (.xlsx)
        </button>
      </div>

      {/* HUB 5: DIGITAL CALENDAR FEEDS (.ICS) & DIRECT 1-CLICK LIVE SYNC */}
      <div className="space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-1">
          <div className="flex items-center gap-2">
            <div className="p-1.5 bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 rounded-xl border border-blue-200 dark:border-blue-800 shadow-sm">
              <Calendar className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-800 dark:text-slate-200">
                Direct Calendar Integrations & Live RFC 5545 Feeds (.ics)
              </h2>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                1-click instant subscription &amp; export for Google Calendar, Apple Calendar (iOS/macOS), and Microsoft Outlook.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-1.5 self-start sm:self-auto">
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" /> Live Dynamic Auto-Sync
            </span>
          </div>
        </div>

        {/* Informational Callout with Direct 1-Click Instructions */}
        <div className="bg-gradient-to-r from-blue-50/90 via-indigo-50/50 to-purple-50/40 dark:from-blue-950/30 dark:via-indigo-950/20 dark:to-purple-950/20 border border-blue-200/80 dark:border-blue-800/60 rounded-2xl p-4 text-xs text-blue-950 dark:text-blue-100 shadow-sm flex flex-col md:flex-row items-start gap-3.5">
          <div className="p-2 bg-blue-600 text-white rounded-xl shrink-0 shadow-sm">
            <Globe className="w-4 h-4" />
          </div>
          <div className="space-y-1.5 flex-1">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="font-extrabold text-xs text-slate-900 dark:text-white">Direct Calendar Connection Guide:</span>
              <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-blue-100 dark:bg-blue-900/60 text-blue-800 dark:text-blue-200 font-mono">RFC 5545 Standard</span>
            </div>
            <p className="text-[11px] text-slate-600 dark:text-slate-300 leading-relaxed">
              • <strong className="text-slate-900 dark:text-white">Google Calendar:</strong> Click <span className="font-semibold text-blue-600 dark:text-blue-400">Add to Google</span> to automatically launch Google Calendar with your subscription pre-configured.<br />
              • <strong className="text-slate-900 dark:text-white">Apple Calendar / iPhone / Mac:</strong> Click <span className="font-semibold text-slate-900 dark:text-slate-200">Apple Calendar</span> to trigger your native calendar app directly via <code className="bg-white/80 dark:bg-slate-900/80 px-1 py-0.5 rounded font-mono text-[10px]">webcal://</code>.<br />
              • <strong className="text-slate-900 dark:text-white">Microsoft Outlook:</strong> Click <span className="font-semibold text-indigo-600 dark:text-indigo-400">Outlook</span> to open Outlook Web or Office 365 with the subscription dialog.<br />
              • <strong className="text-slate-900 dark:text-white">Offline Download:</strong> Use the <span className="font-semibold text-emerald-600 dark:text-emerald-400">.ics</span> button for local double-click file import without online auto-sync.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
          {/* Feed 1: Master Department */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between hover:border-blue-300 dark:hover:border-blue-700 transition-all group">
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-[10px] font-bold uppercase tracking-wider text-blue-600 dark:text-blue-400">Department Master</span>
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-blue-100 dark:bg-blue-900/60 text-blue-800 dark:text-blue-300 font-mono">V{selectedVersionId}</span>
              </div>
              <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-1">Full ACSE Department</h4>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-3.5 leading-tight">All 44 sections &amp; ~1,000 class periods for Deans, HoDs &amp; Administrators.</p>
            </div>

            <div className="space-y-2 pt-1 border-t border-slate-100 dark:border-slate-800/80">
              {/* Primary 1-Click Connect Button */}
              <button
                onClick={() => setActiveCalendarModal({
                  type: 'master',
                  title: `Master Department Timetable (V${selectedVersionId})`,
                  subtitle: 'Full academic schedule across all 44 sections and laboratory rooms.'
                })}
                className="w-full inline-flex items-center justify-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white font-bold px-3 py-2 rounded-xl text-xs transition-all shadow-sm shadow-blue-600/20 cursor-pointer"
              >
                <Share2 className="w-3.5 h-3.5" /> Direct Calendar Connect
              </button>

              {/* Direct Quick Launch Buttons */}
              <div className="grid grid-cols-3 gap-1">
                <button
                  onClick={() => handleOpenGoogleCalendar('master')}
                  className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-blue-50 dark:hover:bg-blue-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-blue-600 dark:hover:text-blue-400 font-bold px-1.5 py-1.5 rounded-lg text-[10px] transition-colors cursor-pointer"
                  title="Add directly to Google Calendar"
                >
                  <span className="text-blue-500 font-extrabold text-[11px]">G</span> Google
                </button>
                <button
                  onClick={() => handleOpenAppleCalendar('master')}
                  className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 font-bold px-1.5 py-1.5 rounded-lg text-[10px] transition-colors cursor-pointer"
                  title="Open in Apple Calendar / iOS via webcal://"
                >
                  <Laptop className="w-3 h-3 text-slate-600 dark:text-slate-300" /> Apple
                </button>
                <button
                  onClick={() => handleOpenOutlook('master')}
                  className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-indigo-600 dark:hover:text-indigo-400 font-bold px-1.5 py-1.5 rounded-lg text-[10px] transition-colors cursor-pointer"
                  title="Add directly to Microsoft Outlook"
                >
                  <span className="text-indigo-500 font-extrabold text-[11px]">O</span> Outlook
                </button>
              </div>

              {/* Download .ics and Copy URL Row */}
              <div className="flex items-center gap-1.5">
                <button
                  onClick={() => handleDownloadIcal('master')}
                  disabled={downloadingIcal}
                  className="flex-1 inline-flex items-center justify-center gap-1 bg-slate-100 dark:bg-slate-800/90 border border-slate-200/80 dark:border-slate-700/80 text-slate-800 dark:text-slate-200 font-bold px-2 py-1.5 rounded-lg text-[11px] hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors cursor-pointer disabled:opacity-50"
                  title="Download offline .ics file"
                >
                  {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} Download .ics
                </button>
                <button
                  onClick={() => handleCopyFeedUrl('master')}
                  className="p-1.5 rounded-lg bg-slate-100 dark:bg-slate-800/90 border border-slate-200/80 dark:border-slate-700/80 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer"
                  title="Copy Feed URL"
                >
                  {copiedFeedUrl === 'master' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
          </div>

          {/* Feed 2: Cohort Calendar */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between hover:border-teal-300 dark:hover:border-teal-700 transition-all group">
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-[10px] font-bold uppercase tracking-wider text-teal-600 dark:text-teal-400">Cohort Track</span>
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-teal-100 dark:bg-teal-900/60 text-teal-800 dark:text-teal-300 font-mono">Stream</span>
              </div>
              <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-1 truncate">{selectedCohortObj?.label || selectedCohortKey}</h4>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-3.5 leading-tight">Aggregated classes, shared electives &amp; core labs for cohort.</p>
            </div>

            <div className="space-y-2 pt-1 border-t border-slate-100 dark:border-slate-800/80">
              {/* Primary 1-Click Connect Button */}
              <button
                onClick={() => setActiveCalendarModal({
                  type: 'cohort',
                  title: `${selectedCohortObj?.label || selectedCohortKey} Cohort Timetable`,
                  subtitle: 'Aggregated academic timetable for selected cohort group.'
                })}
                className="w-full inline-flex items-center justify-center gap-1.5 bg-teal-600 hover:bg-teal-700 text-white font-bold px-3 py-2 rounded-xl text-xs transition-all shadow-sm shadow-teal-600/20 cursor-pointer"
              >
                <Share2 className="w-3.5 h-3.5" /> Direct Calendar Connect
              </button>

              {/* Direct Quick Launch Buttons */}
              <div className="grid grid-cols-3 gap-1">
                <button
                  onClick={() => handleOpenGoogleCalendar('cohort')}
                  className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-teal-50 dark:hover:bg-teal-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-teal-600 dark:hover:text-teal-400 font-bold px-1.5 py-1.5 rounded-lg text-[10px] transition-colors cursor-pointer"
                  title="Add directly to Google Calendar"
                >
                  <span className="text-teal-500 font-extrabold text-[11px]">G</span> Google
                </button>
                <button
                  onClick={() => handleOpenAppleCalendar('cohort')}
                  className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 font-bold px-1.5 py-1.5 rounded-lg text-[10px] transition-colors cursor-pointer"
                  title="Open in Apple Calendar / iOS via webcal://"
                >
                  <Laptop className="w-3 h-3 text-slate-600 dark:text-slate-300" /> Apple
                </button>
                <button
                  onClick={() => handleOpenOutlook('cohort')}
                  className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-indigo-600 dark:hover:text-indigo-400 font-bold px-1.5 py-1.5 rounded-lg text-[10px] transition-colors cursor-pointer"
                  title="Add directly to Microsoft Outlook"
                >
                  <span className="text-indigo-500 font-extrabold text-[11px]">O</span> Outlook
                </button>
              </div>

              {/* Download .ics and Copy URL Row */}
              <div className="flex items-center gap-1.5">
                <button
                  onClick={() => handleDownloadIcal('cohort')}
                  disabled={downloadingIcal}
                  className="flex-1 inline-flex items-center justify-center gap-1 bg-slate-100 dark:bg-slate-800/90 border border-slate-200/80 dark:border-slate-700/80 text-slate-800 dark:text-slate-200 font-bold px-2 py-1.5 rounded-lg text-[11px] hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors cursor-pointer disabled:opacity-50"
                  title="Download offline .ics file"
                >
                  {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} Download .ics
                </button>
                <button
                  onClick={() => handleCopyFeedUrl('cohort')}
                  className="p-1.5 rounded-lg bg-slate-100 dark:bg-slate-800/90 border border-slate-200/80 dark:border-slate-700/80 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer"
                  title="Copy Feed URL"
                >
                  {copiedFeedUrl === 'cohort' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
          </div>

          {/* Feed 3: Section Calendar */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between hover:border-indigo-300 dark:hover:border-indigo-700 transition-all group">
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-[10px] font-bold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">Section Feed</span>
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-indigo-100 dark:bg-indigo-900/60 text-indigo-800 dark:text-indigo-300 font-mono truncate max-w-[85px]">{selectedSectionName}</span>
              </div>
              <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-1 truncate">{selectedSectionName} Schedule</h4>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-3.5 leading-tight">Student-tailored schedule with room numbers &amp; faculty names.</p>
            </div>

            <div className="space-y-2 pt-1 border-t border-slate-100 dark:border-slate-800/80">
              {/* Primary 1-Click Connect Button */}
              <button
                onClick={() => setActiveCalendarModal({
                  type: 'section',
                  title: `${selectedSectionName} Student Class Schedule`,
                  subtitle: `Weekly class schedule with classroom venues for ${selectedSectionName}.`
                })}
                className="w-full inline-flex items-center justify-center gap-1.5 bg-indigo-600 hover:bg-indigo-700 text-white font-bold px-3 py-2 rounded-xl text-xs transition-all shadow-sm shadow-indigo-600/20 cursor-pointer"
              >
                <Share2 className="w-3.5 h-3.5" /> Direct Calendar Connect
              </button>

              {/* Direct Quick Launch Buttons */}
              <div className="grid grid-cols-3 gap-1">
                <button
                  onClick={() => handleOpenGoogleCalendar('section')}
                  className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-indigo-600 dark:hover:text-indigo-400 font-bold px-1.5 py-1.5 rounded-lg text-[10px] transition-colors cursor-pointer"
                  title="Add directly to Google Calendar"
                >
                  <span className="text-indigo-500 font-extrabold text-[11px]">G</span> Google
                </button>
                <button
                  onClick={() => handleOpenAppleCalendar('section')}
                  className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 font-bold px-1.5 py-1.5 rounded-lg text-[10px] transition-colors cursor-pointer"
                  title="Open in Apple Calendar / iOS via webcal://"
                >
                  <Laptop className="w-3 h-3 text-slate-600 dark:text-slate-300" /> Apple
                </button>
                <button
                  onClick={() => handleOpenOutlook('section')}
                  className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-indigo-600 dark:hover:text-indigo-400 font-bold px-1.5 py-1.5 rounded-lg text-[10px] transition-colors cursor-pointer"
                  title="Add directly to Microsoft Outlook"
                >
                  <span className="text-indigo-500 font-extrabold text-[11px]">O</span> Outlook
                </button>
              </div>

              {/* Download .ics and Copy URL Row */}
              <div className="flex items-center gap-1.5">
                <button
                  onClick={() => handleDownloadIcal('section')}
                  disabled={downloadingIcal}
                  className="flex-1 inline-flex items-center justify-center gap-1 bg-slate-100 dark:bg-slate-800/90 border border-slate-200/80 dark:border-slate-700/80 text-slate-800 dark:text-slate-200 font-bold px-2 py-1.5 rounded-lg text-[11px] hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors cursor-pointer disabled:opacity-50"
                  title="Download offline .ics file"
                >
                  {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} Download .ics
                </button>
                <button
                  onClick={() => handleCopyFeedUrl('section')}
                  className="p-1.5 rounded-lg bg-slate-100 dark:bg-slate-800/90 border border-slate-200/80 dark:border-slate-700/80 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer"
                  title="Copy Feed URL"
                >
                  {copiedFeedUrl === 'section' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
          </div>

          {/* Feed 4: Faculty Personal Calendar */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between hover:border-purple-300 dark:hover:border-purple-700 transition-all group">
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-[10px] font-bold uppercase tracking-wider text-purple-600 dark:text-purple-400">Faculty Schedule</span>
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-purple-100 dark:bg-purple-900/60 text-purple-800 dark:text-purple-300 font-mono">Personal</span>
              </div>
              <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-1 truncate">{selectedFacultyObj?.name || 'Selected Faculty'}</h4>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-3.5 leading-tight">Personalized teaching periods &amp; venues synced to mobile calendar.</p>
            </div>

            <div className="space-y-2 pt-1 border-t border-slate-100 dark:border-slate-800/80">
              {/* Primary 1-Click Connect Button */}
              <button
                onClick={() => setActiveCalendarModal({
                  type: 'faculty',
                  title: `${selectedFacultyObj?.name || 'Faculty'} Weekly Schedule`,
                  subtitle: `Teaching timetable and room assignments for ${selectedFacultyObj?.name || 'Faculty'}.`
                })}
                className="w-full inline-flex items-center justify-center gap-1.5 bg-purple-600 hover:bg-purple-700 text-white font-bold px-3 py-2 rounded-xl text-xs transition-all shadow-sm shadow-purple-600/20 cursor-pointer"
              >
                <Share2 className="w-3.5 h-3.5" /> Direct Calendar Connect
              </button>

              {/* Direct Quick Launch Buttons */}
              <div className="grid grid-cols-3 gap-1">
                <button
                  onClick={() => handleOpenGoogleCalendar('faculty')}
                  className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-purple-50 dark:hover:bg-purple-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-purple-600 dark:hover:text-purple-400 font-bold px-1.5 py-1.5 rounded-lg text-[10px] transition-colors cursor-pointer"
                  title="Add directly to Google Calendar"
                >
                  <span className="text-purple-500 font-extrabold text-[11px]">G</span> Google
                </button>
                <button
                  onClick={() => handleOpenAppleCalendar('faculty')}
                  className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 font-bold px-1.5 py-1.5 rounded-lg text-[10px] transition-colors cursor-pointer"
                  title="Open in Apple Calendar / iOS via webcal://"
                >
                  <Laptop className="w-3 h-3 text-slate-600 dark:text-slate-300" /> Apple
                </button>
                <button
                  onClick={() => handleOpenOutlook('faculty')}
                  className="inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 hover:bg-indigo-50 dark:hover:bg-indigo-950/60 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:text-indigo-600 dark:hover:text-indigo-400 font-bold px-1.5 py-1.5 rounded-lg text-[10px] transition-colors cursor-pointer"
                  title="Add directly to Microsoft Outlook"
                >
                  <span className="text-indigo-500 font-extrabold text-[11px]">O</span> Outlook
                </button>
              </div>

              {/* Download .ics and Copy URL Row */}
              <div className="flex items-center gap-1.5">
                <button
                  onClick={() => handleDownloadIcal('faculty')}
                  disabled={downloadingIcal}
                  className="flex-1 inline-flex items-center justify-center gap-1 bg-slate-100 dark:bg-slate-800/90 border border-slate-200/80 dark:border-slate-700/80 text-slate-800 dark:text-slate-200 font-bold px-2 py-1.5 rounded-lg text-[11px] hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors cursor-pointer disabled:opacity-50"
                  title="Download offline .ics file"
                >
                  {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} Download .ics
                </button>
                <button
                  onClick={() => handleCopyFeedUrl('faculty')}
                  className="p-1.5 rounded-lg bg-slate-100 dark:bg-slate-800/90 border border-slate-200/80 dark:border-slate-700/80 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer"
                  title="Copy Feed URL"
                >
                  {copiedFeedUrl === 'faculty' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* Developer JSON API Export */}
        <div className="flex items-center justify-between bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm">
          <div>
            <h4 className="font-bold text-xs text-slate-900 dark:text-white">Developer REST API &amp; Raw JSON Dataset</h4>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">Download the entire JSON payload of Version V{selectedVersionId} for third-party ERP or mobile app integration.</p>
          </div>
          <button
            onClick={handleExportJson}
            disabled={downloadingJson}
            className="inline-flex items-center gap-1.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-200 font-bold px-3 py-1.5 rounded-xl text-xs transition-colors cursor-pointer disabled:opacity-50 shrink-0"
          >
            {downloadingJson ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
            Export Raw JSON
          </button>
        </div>
      </div>

      {/* DIRECT CALENDAR CONNECT MODAL */}
      {activeCalendarModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in duration-200">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl p-6 max-w-xl w-full shadow-2xl space-y-5 animate-in zoom-in-95 duration-200">
            {/* Header */}
            <div className="flex items-start justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-4">
              <div className="flex items-center gap-3">
                <div className="p-2.5 bg-gradient-to-br from-blue-600 to-indigo-600 text-white rounded-2xl shadow-md">
                  <Calendar className="w-6 h-6" />
                </div>
                <div>
                  <h3 className="font-black text-base text-slate-900 dark:text-white">
                    Direct Calendar Import &amp; Live Feed
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {activeCalendarModal.title}
                  </p>
                </div>
              </div>
              <button
                onClick={() => setActiveCalendarModal(null)}
                className="p-2 rounded-xl text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                title="Close"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Direct 1-Click Platform Buttons */}
            <div className="space-y-2.5">
              <div className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                1-Click Direct Launch Options
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {/* 1. Google Calendar */}
                <button
                  onClick={() => {
                    handleOpenGoogleCalendar(activeCalendarModal.type);
                    setActiveCalendarModal(null);
                  }}
                  className="flex items-center justify-between p-3.5 rounded-2xl border border-blue-200 dark:border-blue-900/60 bg-blue-50/60 dark:bg-blue-950/40 hover:bg-blue-100 dark:hover:bg-blue-900/50 transition-all text-left cursor-pointer group"
                >
                  <div className="flex items-center gap-3">
                    <div className="w-9 h-9 rounded-xl bg-white dark:bg-slate-800 shadow-sm border border-blue-200/60 dark:border-blue-800 flex items-center justify-center text-blue-600 font-extrabold text-base">
                      G
                    </div>
                    <div>
                      <div className="font-bold text-xs text-slate-900 dark:text-white group-hover:text-blue-600 dark:group-hover:text-blue-400">
                        Google Calendar
                      </div>
                      <div className="text-[10px] text-slate-500 dark:text-slate-400">
                        Web &amp; Android sync
                      </div>
                    </div>
                  </div>
                  <ExternalLink className="w-4 h-4 text-blue-500 opacity-70 group-hover:opacity-100" />
                </button>

                {/* 2. Apple Calendar */}
                <button
                  onClick={() => {
                    handleOpenAppleCalendar(activeCalendarModal.type);
                    setActiveCalendarModal(null);
                  }}
                  className="flex items-center justify-between p-3.5 rounded-2xl border border-slate-200 dark:border-slate-700 bg-slate-50/80 dark:bg-slate-800/60 hover:bg-slate-100 dark:hover:bg-slate-800 transition-all text-left cursor-pointer group"
                >
                  <div className="flex items-center gap-3">
                    <div className="w-9 h-9 rounded-xl bg-white dark:bg-slate-800 shadow-sm border border-slate-200 dark:border-slate-700 flex items-center justify-center text-slate-900 dark:text-white">
                      <Laptop className="w-4 h-4" />
                    </div>
                    <div>
                      <div className="font-bold text-xs text-slate-900 dark:text-white">
                        Apple Calendar
                      </div>
                      <div className="text-[10px] text-slate-500 dark:text-slate-400">
                        macOS &amp; iOS webcal://
                      </div>
                    </div>
                  </div>
                  <ExternalLink className="w-4 h-4 text-slate-500 opacity-70 group-hover:opacity-100" />
                </button>

                {/* 3. Microsoft Outlook Live */}
                <button
                  onClick={() => {
                    handleOpenOutlook(activeCalendarModal.type, false);
                    setActiveCalendarModal(null);
                  }}
                  className="flex items-center justify-between p-3.5 rounded-2xl border border-indigo-200 dark:border-indigo-900/60 bg-indigo-50/60 dark:bg-indigo-950/40 hover:bg-indigo-100 dark:hover:bg-indigo-900/50 transition-all text-left cursor-pointer group"
                >
                  <div className="flex items-center gap-3">
                    <div className="w-9 h-9 rounded-xl bg-white dark:bg-slate-800 shadow-sm border border-indigo-200/60 dark:border-indigo-800 flex items-center justify-center text-indigo-600 font-extrabold text-base">
                      O
                    </div>
                    <div>
                      <div className="font-bold text-xs text-slate-900 dark:text-white group-hover:text-indigo-600 dark:group-hover:text-indigo-400">
                        Outlook (Personal)
                      </div>
                      <div className="text-[10px] text-slate-500 dark:text-slate-400">
                        Outlook.com / Live
                      </div>
                    </div>
                  </div>
                  <ExternalLink className="w-4 h-4 text-indigo-500 opacity-70 group-hover:opacity-100" />
                </button>

                {/* 4. Microsoft 365 Work/School */}
                <button
                  onClick={() => {
                    handleOpenOutlook(activeCalendarModal.type, true);
                    setActiveCalendarModal(null);
                  }}
                  className="flex items-center justify-between p-3.5 rounded-2xl border border-purple-200 dark:border-purple-900/60 bg-purple-50/60 dark:bg-purple-950/40 hover:bg-purple-100 dark:hover:bg-purple-900/50 transition-all text-left cursor-pointer group"
                >
                  <div className="flex items-center gap-3">
                    <div className="w-9 h-9 rounded-xl bg-white dark:bg-slate-800 shadow-sm border border-purple-200/60 dark:border-purple-800 flex items-center justify-center text-purple-600 font-extrabold text-base">
                      365
                    </div>
                    <div>
                      <div className="font-bold text-xs text-slate-900 dark:text-white group-hover:text-purple-600 dark:group-hover:text-purple-400">
                        Microsoft 365
                      </div>
                      <div className="text-[10px] text-slate-500 dark:text-slate-400">
                        University / Work account
                      </div>
                    </div>
                  </div>
                  <ExternalLink className="w-4 h-4 text-purple-500 opacity-70 group-hover:opacity-100" />
                </button>
              </div>
            </div>

            {/* Offline .ics Download & Direct Feed URL URLs */}
            <div className="space-y-3 pt-2 border-t border-slate-100 dark:border-slate-800">
              <div className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Subscription Feed URLs &amp; Offline File
              </div>

              {/* Offline File Download */}
              <button
                onClick={() => {
                  handleDownloadIcal(activeCalendarModal.type);
                }}
                disabled={downloadingIcal}
                className="w-full inline-flex items-center justify-center gap-2 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-900 dark:text-white font-bold p-3 rounded-2xl text-xs transition-colors cursor-pointer"
              >
                {downloadingIcal ? <Loader2 className="w-4 h-4 animate-spin" /> : <Download className="w-4 h-4 text-emerald-600" />}
                Download Offline .ics File (Double-click to import)
              </button>

              {/* Feed URL Copy Rows */}
              <div className="space-y-2 bg-slate-50 dark:bg-slate-800/60 p-3.5 rounded-2xl border border-slate-200 dark:border-slate-700/80">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-semibold text-slate-700 dark:text-slate-300">HTTPS Feed URL:</span>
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
                        <Copy className="w-3 h-3" /> Copy URL
                      </span>
                    )}
                  </button>
                </div>
                <div className="font-mono text-[10px] text-slate-500 dark:text-slate-400 bg-white dark:bg-slate-900 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 truncate select-all">
                  {getFeedDetails(activeCalendarModal.type).httpUrl}
                </div>

                <div className="flex items-center justify-between text-[11px] pt-1">
                  <span className="font-semibold text-slate-700 dark:text-slate-300">Native Webcal URL (iOS/macOS):</span>
                  <button
                    onClick={() => handleCopyWebcalUrl(activeCalendarModal.type)}
                    className="inline-flex items-center gap-1 text-[11px] font-bold text-purple-600 dark:text-purple-400 hover:underline cursor-pointer"
                  >
                    {copiedWebcalUrl === activeCalendarModal.type ? (
                      <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400">
                        <Check className="w-3 h-3" /> Copied!
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1">
                        <Copy className="w-3 h-3" /> Copy webcal://
                      </span>
                    )}
                  </button>
                </div>
                <div className="font-mono text-[10px] text-slate-500 dark:text-slate-400 bg-white dark:bg-slate-900 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 truncate select-all">
                  {getFeedDetails(activeCalendarModal.type).webcalUrl}
                </div>
              </div>
            </div>

            {/* Mobile / Subscription Instructions */}
            <div className="bg-slate-50 dark:bg-slate-800/40 p-3 rounded-xl border border-slate-200/80 dark:border-slate-700/60 text-[11px] text-slate-500 dark:text-slate-400 space-y-1">
              <p className="font-bold text-slate-700 dark:text-slate-300">📱 Mobile Calendar Quick Steps:</p>
              <p>• <strong>iPhone/iPad:</strong> Click the Apple button or paste the <code className="font-mono text-[10px]">webcal://</code> link in Safari.</p>
              <p>• <strong>Android:</strong> Click the Google button to link your Google account, then enable sync in your Google Calendar app settings.</p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

