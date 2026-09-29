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
  BookOpen
} from 'lucide-react';
import { timetableApi, getApiBaseUrl } from '@/lib/api';
import { Faculty, Section, Room } from '@/lib/types';

export default function ExportPage() {
  // Global & Operation State
  const [syncResult, setSyncResult] = useState<any>(null);
  const [copiedFeedUrl, setCopiedFeedUrl] = useState<string | null>(null);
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
        if (initial.length > 0) setSelectedCohortKey(initial[0].key);
      })
      .catch(() => setCohortGroups([]));

    timetableApi.getFaculty()
      .then(res => {
        const facs = Array.isArray(res.data) ? res.data : [];
        setFacultyList(facs as Faculty[]);
        if (facs.length > 0) setSelectedFacultyId(facs[0].id);
      })
      .catch(() => setFacultyList([]));

    timetableApi.getSections()
      .then(res => {
        const secs = Array.isArray(res.data) ? res.data : (res.data?.items || []);
        setSectionList(secs);
        if (secs.length > 0) setSelectedSectionName(secs[0].name);
      })
      .catch(() => setSectionList([]));

    timetableApi.getRooms()
      .then(res => {
        const rms = Array.isArray(res.data) ? res.data : [];
        setRoomList(rms);
        if (rms.length > 0) setSelectedRoomCode(rms[0].code);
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

      {/* HUB 5: DIGITAL CALENDAR FEEDS (.ICS) & LIVE SYNC */}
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
          <span className="text-[11px] font-semibold text-slate-400">Google Calendar / Apple Calendar / Microsoft Outlook</span>
        </div>

        {/* Informational Callout explaining .ics format */}
        <div className="bg-blue-50 dark:bg-blue-950/40 border border-blue-200 dark:border-blue-800/80 rounded-2xl p-3.5 text-xs text-blue-900 dark:text-blue-200 flex items-start gap-2.5">
          <Info className="w-4 h-4 text-blue-600 dark:text-blue-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <p className="font-semibold leading-relaxed">
              <strong>How .ics Calendar Feeds Work:</strong> An <code className="bg-blue-100 dark:bg-blue-900/60 px-1 py-0.5 rounded font-mono text-[11px]">.ics</code> file is an industry-standard calendar subscription feed, not an Excel sheet or email.
            </p>
            <p className="text-[11px] text-blue-700 dark:text-blue-300 leading-relaxed">
              • <strong>To import into Google Calendar:</strong> Go to <span className="font-semibold">Google Calendar &gt; Settings &gt; Import &amp; export</span> and upload the downloaded <code className="font-mono">.ics</code> file.<br />
              • <strong>To live auto-sync:</strong> Click the <span className="font-semibold">Copy URL (📋)</span> button below, then in Google Calendar click <span className="font-semibold">&quot;+ from URL&quot;</span>. Your phone &amp; laptop calendar will auto-update anytime schedules change!<br />
              • <em>If you want human-readable spreadsheets or printable schedules instead, use the <strong>.xlsx</strong> and <strong>.pdf</strong> download buttons above.</em>
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
          {/* Feed 1: Master Department */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-1">
                <span className="text-[10px] font-bold uppercase tracking-wider text-blue-600 dark:text-blue-400">Department</span>
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-blue-100 dark:bg-blue-900/60 text-blue-800 dark:text-blue-300 font-mono">V{selectedVersionId}</span>
              </div>
              <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-1">Master Timetable</h4>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-3 leading-tight">Complete schedule across all 44 sections and labs.</p>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                onClick={() => handleDownloadIcal('master')}
                disabled={downloadingIcal}
                className="flex-1 inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white font-bold px-2 py-1.5 rounded-lg text-xs hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors cursor-pointer disabled:opacity-50"
              >
                {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} .ics
              </button>
              <button
                onClick={() => handleCopyFeedUrl('master')}
                className="p-1.5 rounded-lg bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer"
                title="Copy Feed URL"
              >
                {copiedFeedUrl === 'master' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>

          {/* Feed 2: Cohort Calendar */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-1">
                <span className="text-[10px] font-bold uppercase tracking-wider text-teal-600 dark:text-teal-400">Cohort Track</span>
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-teal-100 dark:bg-teal-900/60 text-teal-800 dark:text-teal-300 font-mono">Stream</span>
              </div>
              <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-1 truncate">{selectedCohortObj?.label || selectedCohortKey}</h4>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-3 leading-tight">Cohort-wide aggregated periods and shared lab slots.</p>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                onClick={() => handleDownloadIcal('cohort')}
                disabled={downloadingIcal}
                className="flex-1 inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white font-bold px-2 py-1.5 rounded-lg text-xs hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors cursor-pointer disabled:opacity-50"
              >
                {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} .ics
              </button>
              <button
                onClick={() => handleCopyFeedUrl('cohort')}
                className="p-1.5 rounded-lg bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer"
                title="Copy Feed URL"
              >
                {copiedFeedUrl === 'cohort' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>

          {/* Feed 3: Section Calendar */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-1">
                <span className="text-[10px] font-bold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">Section</span>
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-indigo-100 dark:bg-indigo-900/60 text-indigo-800 dark:text-indigo-300 font-mono truncate max-w-[80px]">{selectedSectionName}</span>
              </div>
              <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-1 truncate">{selectedSectionName} Schedule</h4>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-3 leading-tight">Student-tailored schedule with room venues.</p>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                onClick={() => handleDownloadIcal('section')}
                disabled={downloadingIcal}
                className="flex-1 inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white font-bold px-2 py-1.5 rounded-lg text-xs hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors cursor-pointer disabled:opacity-50"
              >
                {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} .ics
              </button>
              <button
                onClick={() => handleCopyFeedUrl('section')}
                className="p-1.5 rounded-lg bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer"
                title="Copy Feed URL"
              >
                {copiedFeedUrl === 'section' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>

          {/* Feed 4: Faculty Personal Calendar */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-1">
                <span className="text-[10px] font-bold uppercase tracking-wider text-purple-600 dark:text-purple-400">Faculty</span>
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-purple-100 dark:bg-purple-900/60 text-purple-800 dark:text-purple-300 font-mono">Personal</span>
              </div>
              <h4 className="font-bold text-xs text-slate-900 dark:text-white mb-1 truncate">{selectedFacultyObj?.name || 'Selected Faculty'}</h4>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-3 leading-tight">Teaching periods synced directly to personal calendar.</p>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                onClick={() => handleDownloadIcal('faculty')}
                disabled={downloadingIcal}
                className="flex-1 inline-flex items-center justify-center gap-1 bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white font-bold px-2 py-1.5 rounded-lg text-xs hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors cursor-pointer disabled:opacity-50"
              >
                {downloadingIcal ? <Loader2 className="w-3 h-3 animate-spin" /> : <Download className="w-3 h-3" />} .ics
              </button>
              <button
                onClick={() => handleCopyFeedUrl('faculty')}
                className="p-1.5 rounded-lg bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 transition-colors cursor-pointer"
                title="Copy Feed URL"
              >
                {copiedFeedUrl === 'faculty' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>
        </div>

        {/* Developer JSON API Export */}
        <div className="flex items-center justify-between bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm">
          <div>
            <h4 className="font-bold text-xs text-slate-900 dark:text-white">Developer REST API & Raw JSON Dataset</h4>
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
    </div>
  );
}
