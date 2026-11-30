'use client';

import React, { useState } from 'react';
import { Upload, FileSpreadsheet, Loader2, AlertCircle } from 'lucide-react';
import { timetableApi } from '@/lib/api';
import type { ExcelImportResult } from '@/lib/types';
import { ClashInspector } from '@/components/clash/ClashInspector';
import { ImportFidelityNotice } from '@/components/import/ImportFidelityNotice';

function getUploadErrorMessage(error: unknown): string {
  if (typeof error !== 'object' || error === null || !('response' in error)) {
    return 'Failed to parse Excel file. Please try again.';
  }

  const response = (error as { response?: { data?: { detail?: unknown } } }).response;
  const detail = response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    const messages = detail.map((item) => {
      if (typeof item === 'object' && item !== null && 'msg' in item) {
        return String((item as { msg: unknown }).msg);
      }
      return JSON.stringify(item);
    });
    if (messages.length > 0) return messages.join('; ');
  }
  return 'Failed to parse Excel file. Please try again.';
}

export default function ImportPage() {
  const [loading, setLoading] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [importResult, setImportResult] = useState<ExcelImportResult | null>(null);

  const handleFileUpload = async (file: File) => {
    if (loading) return;
    if (!file.name.toLowerCase().endsWith('.xlsx') && !file.name.toLowerCase().endsWith('.xls')) {
      setError('Please upload a valid Excel file (.xlsx or .xls)');
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const response = await timetableApi.importExcel(file);
      setImportResult(response.data);
    } catch (uploadError: unknown) {
      setError(getUploadErrorMessage(uploadError));
    } finally {
      setLoading(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (!loading && e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFileUpload(e.dataTransfer.files[0]);
    }
  };

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      handleFileUpload(e.target.files[0]);
    }
    e.target.value = '';
  };

  return (
    <div className="space-y-6 w-full max-w-full">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-[#0d253d] dark:text-[#f7f8f8]">Excel Timetable Ingestion &amp; Clash Inspector</h1>
          <p className="text-xs text-[#64748d] dark:text-[#8a8f98] mt-1">
            Upload any VFSTR university timetable spreadsheet (.xlsx or .xls) for real-time conflict inspection, section audits, faculty workload dossiers, and venue capacity reporting.
          </p>
        </div>
        {importResult && !loading && (
          <button
            type="button"
            onClick={() => { setImportResult(null); setError(null); }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] hover:bg-[#f6f9fc] dark:hover:bg-[#141516] transition-colors cursor-pointer shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
          >
            Clear Report
          </button>
        )}
      </div>

      {/* File Drag and Drop Upload Area */}
      <div
        onDragEnter={(e) => { e.preventDefault(); if (!loading) setIsDragging(true); }}
        onDragOver={(e) => { e.preventDefault(); if (!loading && !isDragging) setIsDragging(true); }}
        onDragLeave={(e) => { e.preventDefault(); setIsDragging(false); }}
        onDrop={handleDrop}
        className={`border-2 border-dashed rounded-2xl p-8 text-center transition-colors shadow-sm relative ${
          loading
            ? 'border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] cursor-wait'
            : isDragging
              ? 'border-[#533afd] bg-[#533afd]/5 cursor-copy'
              : 'border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] hover:border-[#533afd] focus-within:ring-2 focus-within:ring-[#533afd] cursor-pointer'
        }`}
      >
        <input
          type="file"
          accept=".xlsx, .xls"
          disabled={loading}
          onChange={handleFileSelect}
          aria-label="Upload Excel Timetable File"
          className="absolute inset-0 opacity-0 cursor-pointer disabled:cursor-wait w-full h-full focus:outline-none"
        />

        {loading ? (
          <div className="flex flex-col items-center justify-center py-4 space-y-3" role="status" aria-live="polite">
            <Loader2 className="w-10 h-10 text-[#533afd] animate-spin" aria-hidden="true" />
            <div className="font-bold text-[#0d253d] dark:text-[#f7f8f8] text-sm">Parsing Timetable Sheets &amp; Generating Full Report...</div>
            <div className="text-xs text-[#64748d] dark:text-[#8a8f98]">Extracting sections, faculty dossiers, venue rooms, and scheduled slots</div>
          </div>
        ) : (
          <div className="flex flex-col items-center justify-center space-y-3">
            <div className="w-14 h-14 bg-[#533afd]/10 text-[#533afd] dark:text-indigo-300 rounded-2xl flex items-center justify-center border border-[#533afd]/20 shadow-sm">
              <Upload className="w-7 h-7" aria-hidden="true" />
            </div>
            <div>
              <h2 className="font-bold text-[#0d253d] dark:text-[#f7f8f8] text-base">Drag &amp; Drop Timetable Excel File Here</h2>
              <p className="text-xs text-[#64748d] dark:text-[#8a8f98] mt-1">Supports multi-tab `.xlsx` / `.xls` workbooks (up to 15 MB)</p>
            </div>
            <div className="pt-2">
              <span className="inline-flex items-center gap-2 bg-[#533afd] hover:bg-[#442be0] text-white px-5 py-2.5 rounded-xl text-sm font-semibold shadow-sm transition-colors cursor-pointer">
                <FileSpreadsheet className="w-4 h-4" aria-hidden="true" /> Browse Excel File
              </span>
            </div>
          </div>
        )}
      </div>

      {error && (
        <div role="alert" className="p-4 bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 rounded-xl text-red-700 dark:text-red-300 text-xs font-semibold flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      {/* Render Live Clash & Entity Inspector when file is uploaded */}
      {importResult && (
        <>
          <ImportFidelityNotice fidelity={importResult.import_fidelity} />
          <ClashInspector
            filename={importResult.filename}
            totalSections={importResult.total_sections}
            totalSlots={importResult.total_slots}
            hardViolations={importResult.hard_violations}
            roomClashes={importResult.physical_room_clashes ?? importResult.room_clashes}
            physicalRoomClashes={importResult.physical_room_clashes}
            jointSectionSlots={importResult.joint_section_slots}
            facultyClashes={importResult.faculty_clashes}
            clashDetails={importResult.clash_details}
            constraintMatrix={importResult.constraint_matrix}
            totalFaculty={importResult.total_faculty}
            totalRooms={importResult.total_rooms}
            totalSubjects={importResult.total_subjects}
            sectionsReport={importResult.sections_report}
            facultyReport={importResult.faculty_report}
            roomsReport={importResult.rooms_report}
            subjectsReport={importResult.subjects_report}
          />
        </>
      )}
    </div>
  );
}
