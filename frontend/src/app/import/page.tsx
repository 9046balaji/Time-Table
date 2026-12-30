'use client';

import React, { useEffect, useRef, useState } from 'react';
import { Upload, FileSpreadsheet, Loader2, AlertCircle } from 'lucide-react';
import { getApiBaseUrl, timetableApi } from '@/lib/api';
import { AUTH_STATE_EVENT, fetchCurrentUser } from '@/lib/auth';
import type { ApprovalMappingsCommitResult, ApprovalMappingsPreviewResult, ExcelImportResult, GenericWorkbookEvidenceResult } from '@/lib/types';
import { ClashInspector } from '@/components/clash/ClashInspector';
import { ImportFidelityNotice } from '@/components/import/ImportFidelityNotice';
import { ImportCalendarWarningNotice } from '@/components/import/ImportCalendarWarningNotice';
import { UniversalColumnMapper } from '@/components/import/UniversalColumnMapper';
import { GenericWorkbookReviewApplyPanel } from '@/components/import/GenericWorkbookReviewApplyPanel';
import { ApprovalMappingReviewWorkspace } from '@/components/import/ApprovalMappingReviewWorkspace';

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
  const authScopeGeneration = useRef(0);
  const [loading, setLoading] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [importResult, setImportResult] = useState<ExcelImportResult | null>(null);
  const [showColumnMapper, setShowColumnMapper] = useState(false);
  const [customHeadersInput, setCustomHeadersInput] = useState('Section, Course Code, Course Title, Faculty, Room, Lecture Hours, Lab Hours');
  const [columnMapping, setColumnMapping] = useState<Record<string, string>>({
    section_name: 'Section',
    subject_code: 'Course Code',
  });
  const [approvalFile, setApprovalFile] = useState<File | null>(null);
  const [approvalPreview, setApprovalPreview] = useState<ApprovalMappingsPreviewResult | null>(null);
  const [approvalCommit, setApprovalCommit] = useState<ApprovalMappingsCommitResult | null>(null);
  const [reviewBatchId, setReviewBatchId] = useState<number | null>(null);
  const [approvalBusy, setApprovalBusy] = useState(false);
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const [isSuperAdmin, setIsSuperAdmin] = useState(false);
  const [canManageImport, setCanManageImport] = useState(false);
  const [sourceFile, setSourceFile] = useState<File | null>(null);
  const [sourceEvidenceCommit, setSourceEvidenceCommit] = useState<GenericWorkbookEvidenceResult | null>(null);
  const [latestSourceEvidence, setLatestSourceEvidence] = useState<GenericWorkbookEvidenceResult | null>(null);
  const [sourceEvidenceBusy, setSourceEvidenceBusy] = useState(false);
  const [sourceEvidenceLoading, setSourceEvidenceLoading] = useState(false);
  const [sourceEvidenceError, setSourceEvidenceError] = useState<string | null>(null);

  useEffect(() => {
    const storedBatchId = Number(window.localStorage.getItem('cse4ApprovalReviewBatchId'));
    if (Number.isSafeInteger(storedBatchId) && storedBatchId > 0) setReviewBatchId(storedBatchId);
  }, []);

  useEffect(() => {
    let active = true;
    let roleRequest = 0;
    const loadRole = async () => {
      const requestId = ++roleRequest;
      setIsSuperAdmin(false);
      setCanManageImport(false);
      setLatestSourceEvidence(null);
      setSourceEvidenceCommit(null);
      setSourceEvidenceError(null);
      try {
        const result = await fetchCurrentUser(getApiBaseUrl());
        if (!result.ok || !result.data) return;
        const identity = result.data as { role?: string };
        if (active && requestId === roleRequest) {
          const role = String(identity.role || '').toUpperCase();
          const superAdmin = role === 'SUPER_ADMIN';
          const canManageEvidence = ['SUPER_ADMIN', 'ADMIN', 'INSTITUTION_ADMIN'].includes(role);
          setIsSuperAdmin(superAdmin);
          setCanManageImport(canManageEvidence);
          if (superAdmin) {
            try {
              const latest = await timetableApi.getLatestCSE4ApprovalMappingsBatch();
              if (active && requestId === roleRequest && latest.data?.batch_id) {
                setReviewBatchId(latest.data.batch_id);
                window.localStorage.setItem('cse4ApprovalReviewBatchId', String(latest.data.batch_id));
              }
            } catch {
              // Keep the last locally remembered batch available if the lookup fails.
            }
          }
          if (canManageEvidence) {
            setSourceEvidenceLoading(true);
            try {
              const latestEvidence = await timetableApi.getLatestGenericWorkbookEvidence();
              if (active && requestId === roleRequest) setLatestSourceEvidence(latestEvidence.data);
            } catch (loadError: unknown) {
              if (active && requestId === roleRequest) setSourceEvidenceError(getUploadErrorMessage(loadError));
            } finally {
              if (active && requestId === roleRequest) setSourceEvidenceLoading(false);
            }
          } else if (active && requestId === roleRequest) {
            setSourceEvidenceLoading(false);
          }
        }
      } catch {
        if (active && requestId === roleRequest) {
          setIsSuperAdmin(false);
          setCanManageImport(false);
          setSourceEvidenceLoading(false);
        }
      }
    };
    const handleAuthStateChange = () => {
      authScopeGeneration.current += 1;
      setImportResult(null);
      setSourceFile(null);
      setSourceEvidenceCommit(null);
      setSourceEvidenceError(null);
      setLoading(false);
      setSourceEvidenceBusy(false);
      setError(null);
      void loadRole();
    };
    void loadRole();
    window.addEventListener(AUTH_STATE_EVENT, handleAuthStateChange);
    return () => {
      active = false;
      window.removeEventListener(AUTH_STATE_EVENT, handleAuthStateChange);
    };
  }, []);

  const handleFileUpload = async (file: File) => {
    if (loading) return;
    const requestScope = authScopeGeneration.current;
    setImportResult(null);
    setSourceFile(file);
    setSourceEvidenceCommit(null);
    setSourceEvidenceError(null);
    if (!file.name.toLowerCase().endsWith('.xlsx')) {
      setError('Please upload an .xlsx workbook. Legacy .xls files are not supported.');
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const response = await timetableApi.importExcel(file);
      if (requestScope === authScopeGeneration.current) setImportResult(response.data);
    } catch (uploadError: unknown) {
      if (requestScope === authScopeGeneration.current) setError(getUploadErrorMessage(uploadError));
    } finally {
      if (requestScope === authScopeGeneration.current) setLoading(false);
    }
  };

  const clearReport = () => {
    setImportResult(null);
    setSourceFile(null);
    setSourceEvidenceCommit(null);
    setSourceEvidenceError(null);
    setError(null);
  };

  const sourceCountRows = Object.entries(importResult?.calendar_configuration?.source_data_status ?? {})
    .filter(([, value]) => typeof value === 'number') as Array<[string, number]>;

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

  const handleApprovalFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] ?? null;
    setApprovalFile(file);
    setApprovalPreview(null);
    setApprovalCommit(null);
    setApprovalError(null);
    e.target.value = '';
  };

  const previewApprovalMappings = async () => {
    if (!approvalFile || approvalBusy) return;
    setApprovalBusy(true);
    setApprovalError(null);
    setApprovalCommit(null);
    try {
      const response = await timetableApi.previewCSE4ApprovalMappings(approvalFile);
      setApprovalPreview(response.data);
    } catch (previewError: unknown) {
      setApprovalPreview(null);
      setApprovalError(getUploadErrorMessage(previewError));
    } finally {
      setApprovalBusy(false);
    }
  };

  const saveApprovalMappings = async () => {
    if (!approvalFile || !approvalPreview || approvalBusy) return;
    setApprovalBusy(true);
    setApprovalError(null);
    try {
      const response = await timetableApi.commitCSE4ApprovalMappings(
        approvalFile,
        approvalPreview.source_fingerprint,
      );
      setApprovalCommit(response.data);
      setReviewBatchId(response.data.batch_id);
      window.localStorage.setItem('cse4ApprovalReviewBatchId', String(response.data.batch_id));
    } catch (commitError: unknown) {
      setApprovalCommit(null);
      setApprovalError(getUploadErrorMessage(commitError));
    } finally {
      setApprovalBusy(false);
    }
  };

  const saveGenericWorkbookEvidence = async () => {
    if (!sourceFile || !importResult?.source_fingerprint || sourceEvidenceBusy) return;
    const requestScope = authScopeGeneration.current;
    setSourceEvidenceBusy(true);
    setSourceEvidenceError(null);
    try {
      const response = await timetableApi.commitGenericWorkbookEvidence(
        sourceFile,
        importResult.source_fingerprint,
        columnMapping,
      );
      if (requestScope === authScopeGeneration.current) {
        setSourceEvidenceCommit(response.data);
        setLatestSourceEvidence(response.data);
      }
    } catch (commitError: unknown) {
      if (requestScope === authScopeGeneration.current) setSourceEvidenceError(getUploadErrorMessage(commitError));
    } finally {
      if (requestScope === authScopeGeneration.current) setSourceEvidenceBusy(false);
    }
  };

  return (
    <div className="space-y-6 w-full max-w-full">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-[#0d253d] dark:text-[#f7f8f8]">Excel Timetable Ingestion &amp; Clash Inspector</h1>
          <p className="text-xs text-[#475569] dark:text-[#8a8f98] mt-1">
            Upload a timetable spreadsheet (.xlsx) for conflict inspection, section audits, faculty workload, and room utilization reporting.
          </p>
        </div>
        {importResult && !loading && (
          <button
            type="button"
            onClick={clearReport}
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
          accept=".xlsx"
          disabled={loading}
          onChange={handleFileSelect}
          aria-label="Upload Excel Timetable File"
          className="absolute inset-0 opacity-0 cursor-pointer disabled:cursor-wait w-full h-full focus:outline-none"
        />

        {loading ? (
          <div className="flex flex-col items-center justify-center py-4 space-y-3" role="status" aria-live="polite">
            <Loader2 className="w-10 h-10 text-[#533afd] animate-spin" aria-hidden="true" />
            <div className="font-bold text-[#0d253d] dark:text-[#f7f8f8] text-sm">Parsing timetable sheets and generating preview…</div>
            <div className="text-xs text-[#475569] dark:text-[#8a8f98]">Extracting sections, faculty, rooms, and scheduled slots</div>
          </div>
        ) : (
          <div className="flex flex-col items-center justify-center space-y-3">
            <div className="w-14 h-14 bg-[#533afd]/10 text-[#533afd] dark:text-indigo-300 rounded-2xl flex items-center justify-center border border-[#533afd]/20 shadow-sm">
              <Upload className="w-7 h-7" aria-hidden="true" />
            </div>
            <div>
              <h2 className="font-bold text-[#0d253d] dark:text-[#f7f8f8] text-base">Drag &amp; Drop Timetable Excel File Here</h2>
              <p className="text-xs text-[#475569] dark:text-[#8a8f98] mt-1">Supports multi-tab `.xlsx` workbooks (up to 15 MB)</p>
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

      {isSuperAdmin && <section aria-labelledby="approval-mappings-heading" className="space-y-4 rounded-xl border border-[#d8dee8] dark:border-[#30333a] bg-white dark:bg-[#0f1011] p-4 sm:p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="max-w-3xl">
            <h2 id="approval-mappings-heading" className="text-sm font-semibold text-[#0d253d] dark:text-[#f7f8f8]">
              CSE4 source-based approval mappings
            </h2>
            <p className="mt-1 text-xs leading-5 text-[#526176] dark:text-[#a5acb8]">
              Store the College B mapping workbook as review evidence for 2026–27, Semester 1. Proposed rooms, faculty, demand, and joint classes remain pending and will not change timetable configuration.
            </p>
          </div>
          <span className="shrink-0 rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
            Pending approval only
          </span>
        </div>

        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <label className="min-w-0 flex-1 text-xs font-medium text-[#0d253d] dark:text-[#f7f8f8]">
            Mapping workbook (.xlsx)
            <input
              type="file"
              accept=".xlsx"
              aria-label="Upload CSE4 source-based approval mappings workbook"
              disabled={approvalBusy}
              onChange={handleApprovalFileSelect}
              className="mt-1.5 block w-full cursor-pointer rounded-md border border-[#d8dee8] bg-white p-2 text-xs text-[#26364a] file:mr-3 file:rounded file:border-0 file:bg-[#edf0f5] file:px-3 file:py-1.5 file:text-xs file:font-semibold dark:border-[#30333a] dark:bg-[#141516] dark:text-[#e5e7eb] dark:file:bg-[#25272b]"
            />
            <span className="mt-1 block truncate text-[11px] font-normal text-[#475569] dark:text-[#9299a6]">
              {approvalFile?.name ?? 'Choose CSE4_Source_Based_Approval_Mappings.xlsx'}
            </span>
          </label>
          <button
            type="button"
            onClick={previewApprovalMappings}
            disabled={!approvalFile || approvalBusy}
            className="inline-flex min-h-9 items-center justify-center gap-2 rounded-md bg-[#533afd] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#442be0] disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-2"
          >
            {approvalBusy && !approvalPreview ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
            {approvalBusy && !approvalPreview ? 'Checking workbook…' : 'Preview mappings'}
          </button>
        </div>

        {approvalError && (
          <div role="alert" className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{approvalError}</span>
          </div>
        )}

        {approvalPreview && (
          <div className="space-y-3 border-t border-[#e6eaf0] pt-4 dark:border-[#272a30]">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <p className="text-xs font-semibold text-[#20334c] dark:text-[#e5e7eb]">{approvalPreview.filename}</p>
                <p className="mt-1 text-[11px] text-[#526176] dark:text-[#a5acb8]">
                  {approvalPreview.total_source_records.toLocaleString()} source rows across {Object.keys(approvalPreview.source_counts).length} sheets. This preview did not write to the database.
                </p>
              </div>
              <button
                type="button"
                onClick={saveApprovalMappings}
                disabled={approvalBusy || approvalCommit !== null}
                className="inline-flex min-h-9 shrink-0 items-center justify-center gap-2 rounded-md border border-[#c9c2ff] bg-[#f4f2ff] px-3.5 py-2 text-xs font-semibold text-[#3923c8] hover:bg-[#ebe8ff] disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-2 dark:border-[#494078] dark:bg-[#1c1930] dark:text-[#c9c1ff] dark:hover:bg-[#24203d]"
              >
                {approvalBusy && approvalPreview ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
                {approvalBusy && approvalPreview ? 'Saving pending evidence…' : 'Store pending evidence'}
              </button>
            </div>
            <dl className="grid grid-cols-2 gap-x-5 gap-y-2 rounded-md bg-[#f7f8fa] p-3 text-xs dark:bg-[#17191c] sm:grid-cols-4">
              {Object.entries(approvalPreview.source_counts).map(([sheet, count]) => (
                <div key={sheet} className="min-w-0">
                  <dt className="truncate text-[11px] text-[#475569] dark:text-[#9299a6]">{sheet}</dt>
                  <dd className="mt-0.5 font-semibold tabular-nums text-[#20334c] dark:text-[#e5e7eb]">{count.toLocaleString()}</dd>
                </div>
              ))}
            </dl>
            <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] leading-5 text-amber-950 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-100">
              <p className="font-semibold">{approvalPreview.proposal_summary.room_proposals} of 446 activities have proposed rooms; {approvalPreview.proposal_summary.room_proposals_unresolved} remain without a proposed room.</p>
              <p>{approvalPreview.proposal_summary.additional_room_proposals} are additional source-based suggestions. {approvalPreview.proposal_summary.pending_demand_and_joint_event_rows} demand and joint-event rows remain pending.</p>
              {approvalPreview.proposal_summary.known_room_collision && (
                <p className="mt-1">Room conflict to review: {approvalPreview.proposal_summary.known_room_collision.occurrence} has {approvalPreview.proposal_summary.known_room_collision.overlap_evidence}; it is not auto-assigned.</p>
              )}
            </div>
          </div>
        )}

        {approvalCommit && (
          <div role="status" aria-live="polite" className="rounded-md border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-950 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-100">
            <p className="font-semibold">Source rows {approvalCommit.status === 'RECONCILED' ? 'saved and reconciled' : 'saved'} as pending evidence (batch {approvalCommit.batch_id}).</p>
            <p className="mt-1">{Object.values(approvalCommit.counts).reduce((total, row) => total + row.readback, 0).toLocaleString()} rows read back across {Object.keys(approvalCommit.counts).length} sheets. No operational timetable configuration was applied.</p>
          </div>
        )}
        {reviewBatchId && <ApprovalMappingReviewWorkspace batchId={reviewBatchId} />}
      </section>}

      {canManageImport && sourceEvidenceLoading && <p role="status" className="text-xs text-[#475569] dark:text-[#9299a6]">Loading the latest pending workbook evidence for this institution…</p>}
      {sourceEvidenceError && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
          {sourceEvidenceError}
        </div>
      )}
      {canManageImport && latestSourceEvidence && (
        <section aria-label="Latest stored workbook evidence" className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-950 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-100">
          <p className="font-semibold">Latest workbook source rows are stored for review ({latestSourceEvidence.source_filename}, batch {latestSourceEvidence.batch_id}).</p>
          <p className="mt-1">{latestSourceEvidence.readback_complete
            ? `${latestSourceEvidence.total_readback_rows.toLocaleString()} rows read back across ${Object.keys(latestSourceEvidence.counts).length} worksheets.`
            : `Readback needs review: ${latestSourceEvidence.field_diff_total} worksheet row sets differ from the saved source evidence.`} Operational timetable configuration was not applied.</p>
        </section>
      )}

      {/* Render Live Clash & Entity Inspector when file is uploaded */}
      {importResult && (() => {
        const isStoredSourceEvidence = Boolean(
          importResult.source_fingerprint
          && sourceEvidenceCommit?.source_fingerprint === importResult.source_fingerprint,
        );
        return (
        <>
          <section aria-labelledby="preview-status-heading" className="rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/30 p-4">
            <h2 id="preview-status-heading" className="text-sm font-bold text-amber-900 dark:text-amber-200">{isStoredSourceEvidence ? 'Source workbook stored as pending evidence' : 'Preview only — not saved to the database'}</h2>
            <p className="mt-1 text-xs text-amber-800 dark:text-amber-300">Source file: {importResult.filename}. Pending evidence preserves the worksheet rows for review but does not create or update operational institution configuration.</p>
            {importResult.source_fingerprint && <p className="mt-1 break-all font-mono text-[11px] text-amber-800 dark:text-amber-300">SHA-256: {importResult.source_fingerprint}</p>}
            {canManageImport && importResult.source_fingerprint && (
              <button
                type="button"
                onClick={saveGenericWorkbookEvidence}
                disabled={sourceEvidenceBusy || isStoredSourceEvidence}
                className="mt-3 inline-flex min-h-9 items-center gap-2 rounded-md border border-[#c9c2ff] bg-[#f4f2ff] px-3.5 py-2 text-xs font-semibold text-[#3923c8] hover:bg-[#ebe8ff] disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-2 dark:border-[#494078] dark:bg-[#1c1930] dark:text-[#c9c1ff] dark:hover:bg-[#24203d]"
              >
                {sourceEvidenceBusy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
                {sourceEvidenceBusy ? 'Saving pending evidence…' : isStoredSourceEvidence ? 'Stored as pending evidence' : 'Store worksheet rows for review'}
              </button>
            )}
            {sourceCountRows.length > 0 && <ul className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
              {sourceCountRows.map(([name, count]) => <li key={name} className="rounded-lg bg-white/70 dark:bg-black/20 px-3 py-2"><span className="text-[#475569] dark:text-[#8a8f98]">{name}</span><strong className="ml-2">{count}</strong></li>)}
            </ul>}
          </section>
          <ImportFidelityNotice fidelity={importResult.import_fidelity} />
          <ImportCalendarWarningNotice calendarConfiguration={importResult.calendar_configuration} />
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
        );
      })()}

      {/* Collapsible Universal Spreadsheet Column Mapper */}
      <div className="rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] p-4 space-y-3">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-[#0d253d] dark:text-[#f7f8f8]">
              Proposed Spreadsheet Column Mapping
            </h2>
            <p className="text-xs text-[#475569] dark:text-[#8a8f98]">
              Choose source headers for review. The mapping is saved as pending metadata and is not applied to operational data yet.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowColumnMapper((prev) => !prev)}
            className="px-3 py-1.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] hover:bg-[#f6f9fc] dark:hover:bg-[#141516] cursor-pointer"
          >
            {showColumnMapper ? 'Hide Column Mapper' : 'Open Column Mapper'}
          </button>
        </div>

        {showColumnMapper && (
          <div className="space-y-3 pt-2 border-t border-[#e3e8ee] dark:border-[#23252a]">
            <label className="block text-xs font-medium text-[#0d253d] dark:text-[#f7f8f8]">
              Detected / Comma-Separated Spreadsheet Headers
              <input
                type="text"
                value={customHeadersInput}
                onChange={(e) => setCustomHeadersInput(e.target.value)}
                className="mt-1 w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-transparent px-3 py-1.5 text-xs"
              />
            </label>
            <UniversalColumnMapper
              sourceHeaders={customHeadersInput.split(',').map((h) => h.trim()).filter(Boolean)}
              mapping={columnMapping}
              onChange={setColumnMapping}
            />
          </div>
        )}
      </div>

      {/* Canonical Master-Data Review & Apply (8 Entities, Revision/Digest Bound) */}
      {canManageImport && <GenericWorkbookReviewApplyPanel />}
    </div>
  );
}
