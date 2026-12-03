"use client";

import { formatApiError } from "@/lib/api-errors";
import { usePendingMasterMutation } from "@/hooks/useDirtyForm";
import React, { useState } from "react";
import { Download, FileUp, RefreshCw, ShieldCheck, CheckCircle2, Files, Upload, SlidersHorizontal } from "lucide-react";
import { confirmDiscardMasterChanges } from "@/hooks/useDirtyForm";
import { timetableApi } from "@/lib/api";
import { BulkMasterStateEditor } from './BulkMasterStateEditor';
import { CSVImportPreview, CSVImportResult, MasterImportEntity } from "@/lib/types";

const entities: Array<{ id: MasterImportEntity; label: string }> = [
  { id: "faculty", label: "Faculty" },
  { id: "rooms", label: "Venues & labs" },
  { id: "subjects", label: "Curriculum courses" },
  { id: "sections", label: "Student sections" },
  { id: "assignments", label: "Section-course faculty assignments" },
];

function errorMessage(error: unknown): string {
  return formatApiError(error);
}

function downloadBlob(blob: Blob, filename: string) {
  const url = window.URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  // Let the browser start consuming the blob before releasing its object URL.
  window.setTimeout(() => window.URL.revokeObjectURL(url), 1000);
}

export function BulkMasterDataTools() {
  const [task, setTask] = useState<"import" | "export" | "bulk">("import");
  const [downloadNotice, setDownloadNotice] = useState<string | null>(null);
  const [entity, setEntity] = useState<MasterImportEntity>("faculty");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<CSVImportPreview | null>(null);
  const [result, setResult] = useState<CSVImportResult | null>(null);
  const [busy, setBusy] = useState<"preview" | "commit" | "template" | "export" | null>(null);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  usePendingMasterMutation(busy === 'commit');

  const downloadTemplate = async () => {
    setBusy("template");
    setError(null);
    try {
      const response = await timetableApi.downloadCSVTemplate(entity);
      downloadBlob(response.data, `${entity}-template.csv`);
      setDownloadNotice("CSV template downloaded. Fill it in, then choose your completed file.");
    } catch (requestError: unknown) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(null);
    }
  };

  const runPreview = async () => {
    if (!file || busy) return;
    setBusy("preview");
    setError(null);
    setResult(null);
    try {
      const response = await timetableApi.previewCSV(entity, file);
      setPreview(response.data);
    } catch (requestError: unknown) {
      setError(errorMessage(requestError));
      setPreview(null);
    } finally {
      setBusy(null);
    }
  };

  const commitImport = async () => {
    if (!file || !preview?.can_commit || busy || result?.success) return;
    setBusy("commit");
    setError(null);
    try {
      const response = await timetableApi.importCSVData(entity, file);
      setResult(response.data);
      if (!response.data.success) setError(response.data.errors.join(" ") || response.data.message);
    } catch (requestError: unknown) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(null);
    }
  };

  const exportSnapshot = async () => {
    setBusy("export");
    setError(null);
    try {
      const response = await timetableApi.exportMasterData();
      downloadBlob(response.data, "vfstr-master-data-snapshot.json");
      setDownloadNotice("Master-data snapshot downloaded.");
    } catch (requestError: unknown) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(null);
    }
  };

  const stage = preview?.can_commit || result?.success ? 3 : file ? 2 : 1;
  const entityLabel = entities.find((item) => item.id === entity)?.label || entity;
  const exportGroups = ['Departments', 'Branches', 'Academic periods', 'Faculty', 'Venues & labs', 'Curriculum courses', 'Student sections', 'Teaching assignments', 'Combined cohorts', 'Protected-time locks', 'Time slots'];
  return (
    <section className="it-workspace" aria-labelledby="bulk-master-title">
      <h2 id="bulk-master-title" className="sr-only">Import &amp; export</h2>
      <nav className="it-task-tabs" aria-label="Data tools">{([{ id: 'import', label: 'Import CSV', icon: Upload }, { id: 'export', label: 'Export snapshot', icon: Download }, { id: 'bulk', label: 'Bulk changes', icon: SlidersHorizontal }] as const).map((item) => <button key={item.id} type="button" disabled={busy !== null || bulkBusy} aria-pressed={task === item.id} onClick={() => { if (!confirmDiscardMasterChanges()) return; setTask(item.id); setError(null); setDownloadNotice(null); }}><item.icon aria-hidden="true" />{item.label}</button>)}</nav>
      {downloadNotice && <div role="status" className="it-notice it-notice-success"><CheckCircle2 aria-hidden="true" /><span>{downloadNotice}</span></div>}
      {error && <div role="alert" className="it-notice it-notice-error">{error}</div>}
      {task === 'import' && <div className="it-tools-layout"><article className="it-panel it-content">
        <ol className="it-steps" aria-label="Import progress">{['Prepare file', 'Review rows', 'Import records'].map((label, index) => <li key={label} className="it-step" aria-current={stage === index + 1 ? 'step' : undefined}><span>{stage > index + 1 ? <CheckCircle2 size={14} aria-label="Complete" /> : index + 1}</span>{label}</li>)}</ol>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="it-heading !text-base">Import {entityLabel.toLowerCase()}</h3>
            <p className="it-description">Choose a record type and upload its completed CSV template.</p>
          </div>
          <button type="button" onClick={() => void downloadTemplate()} disabled={busy !== null} className="it-button shrink-0"><Download aria-hidden="true" />{busy === 'template' ? 'Preparing…' : 'Download CSV template'}</button>
        </div>
        <label className="it-field mt-5 max-w-sm">Entity<select disabled={busy !== null} value={entity} onChange={(event) => { setEntity(event.target.value as MasterImportEntity); setFile(null); setPreview(null); setResult(null); setError(null); setDownloadNotice(null); }}>{entities.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label>
        <label className="it-upload cursor-pointer relative">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-[var(--color-border)] bg-[var(--color-card)]">
            <FileUp aria-hidden="true" />
          </div>
          <span className="sr-only">Choose CSV file</span>
          <input key={entity} aria-label="Choose CSV file" disabled={busy !== null} type="file" accept=".csv,text/csv" className="sr-only" onChange={(event) => { const chosen = event.currentTarget.files?.[0] || null; event.currentTarget.value = ''; setFile(chosen); setPreview(null); setResult(null); setError(null); }} />
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-card)] px-3 py-1.5 text-xs font-semibold text-[var(--color-text-primary)]">
            <Upload size={13} aria-hidden="true" />
            {file ? 'Replace CSV file' : 'Choose CSV file'}
          </span>
          <p className="it-record-meta m-0">{file ? `${file.name} · ${(file.size / 1024).toFixed(1)} KB` : 'Select the completed CSV template. Previewing makes zero database changes.'}</p>
        </label>
        {preview && (
          <div className="it-preview space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="it-badge">{preview.can_commit ? 'Ready to import' : 'Corrections needed'}</span>
                <strong className="text-sm tabular-nums text-[var(--color-text-primary)]">{preview.valid_count} of {preview.total_rows} rows valid</strong>
              </div>
              <div className="flex items-center gap-2 text-xs tabular-nums text-[var(--color-text-muted)]">
                <span>Accepted: <strong>{preview.accepted_rows.length}</strong></span>
                <span>Errors: <strong>{preview.errors.length}</strong></span>
              </div>
            </div>
            <p className="it-description m-0">{preview.can_commit ? 'All rows passed validation. Review and confirm when ready to commit.' : 'Resolve each row error below, re-select the updated file, and preview again.'}</p>
            {preview.errors.length > 0 && <ul className="it-error-list" aria-label="CSV row errors">{preview.errors.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul>}
            {preview.accepted_rows.length > 0 && (
              <details className="it-note m-0 pt-1">
                <summary className="cursor-pointer font-semibold text-[var(--color-text-primary)]">Accepted row numbers ({preview.accepted_rows.length})</summary>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {preview.accepted_rows.map((rowNum) => <span key={rowNum} className="it-badge tabular-nums">Row {rowNum}</span>)}
                </div>
              </details>
            )}
          </div>
        )}
        {result?.success ? (
          <div role="status" aria-live="polite" className="it-notice it-notice-success mt-5"><CheckCircle2 aria-hidden="true" /><div><strong>Import complete</strong><p className="mt-0.5">{result.message}</p>{(result.warnings || []).map((warning, index) => <p key={`${index}-${warning}`} className="mt-1 text-amber-700 dark:text-amber-300">{warning}</p>)}</div></div>
        ) : (
          <div className="it-actions mt-5 pt-4 border-t border-[var(--color-border-subtle)]">
            <button type="button" onClick={() => void runPreview()} disabled={!file || busy !== null} className="it-button it-button-primary"><RefreshCw aria-hidden="true" className={busy === 'preview' ? 'animate-spin motion-reduce:animate-none' : ''} />{busy === 'preview' ? 'Checking rows…' : 'Preview import'}</button>
            {preview && <button type="button" onClick={() => void commitImport()} disabled={!preview.can_commit || busy !== null} className="it-button"><Upload aria-hidden="true" />{busy === 'commit' ? 'Importing…' : `Import ${preview.valid_count} ${preview.valid_count === 1 ? 'record' : 'records'}`}</button>}
          </div>
        )}
      </article><aside className="it-guidance" aria-label="Import guidance"><div><h3>Start with the right template</h3><p className="mt-2">Each record type has its own columns and reference fields.</p></div><div><h3>Before you import</h3><ul><li>Keep the column headings unchanged.</li><li>Use existing IDs for related records.</li><li>Resolve duplicate rows in the import file.</li><li>Correct every reported error.</li></ul><p className="mt-3">The complete file is saved together. A failed validation leaves records unchanged.</p></div></aside></div>}
      {task === 'export' && <article className="it-panel it-content"><span className="it-kicker">Archival only</span><h3 className="it-heading mt-1.5 !text-base">Export master-data snapshot</h3><p className="it-description">Download the current configuration as JSON for review and archival. Record IDs and relationships are included.</p><div className="it-export-grid">{exportGroups.map((group) => <div key={group} className="it-export-item"><Files aria-hidden="true" />{group}</div>)}</div><div className="it-notice it-notice-warning" role="note"><ShieldCheck aria-hidden="true" /><p><strong>Archival snapshot only.</strong> This includes master records, not timetable history. The file cannot restore configuration automatically.</p></div><button type="button" onClick={() => void exportSnapshot()} disabled={busy !== null} className="it-button it-button-primary"><Download aria-hidden="true" />{busy === 'export' ? 'Preparing snapshot…' : 'Download JSON snapshot'}</button></article>}
      <div hidden={task !== 'bulk'}><BulkMasterStateEditor embedded active={task === 'bulk'} onBusyChange={setBulkBusy} /></div>
    </section>
  );
}
