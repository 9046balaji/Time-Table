'use client';
import { authenticatedFetch } from '@/lib/auth';

import { useMemo, useState, type ReactNode } from 'react';
import { getApiBaseUrl } from '@/lib/api';
import { ArrowDown, ArrowUp, Download, Search, ChevronLeft, ChevronRight, X } from 'lucide-react';

export type ResultColumn<T> = { key: string; label: string; value: (row: T) => string | number; sortValue?: (row:T)=>string|number; render?: (row: T) => ReactNode };

export function csvCell(value: string | number): string {
  const text = String(value);
  const safe = /^[\s]*[=+@-]/.test(text) ? `'${text}` : text;
  return `"${safe.replace(/"/g, '""')}"`;
}

export function downloadRows<T>(filename: string, rows: T[], columns: ResultColumn<T>[]) {
  const csv = '\uFEFF' + [columns.map(c => csvCell(c.label)).join(','), ...rows.map(row => columns.map(c => csvCell(c.value(row))).join(','))].join('\r\n');
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a'); link.href = url; link.download = `${filename}.csv`; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function StudioExportActions<T>({
  title,
  filename,
  rows,
  columns,
}: {
  title: string;
  filename: string;
  rows: T[];
  columns: ResultColumn<T>[];
}) {
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState('');
  const exportReport = async (format: 'xlsx' | 'pdf') => {
    setExporting(true);
    setExportError('');
    try {
      const response = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/agent/reports/export`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title,
          format,
          headers: columns.map((c) => c.label),
          rows: rows.map((row) => columns.map((c) => c.value(row))),
        }),
      });
      if (!response.ok) {
        const data: { detail?: string } = await response.json();
        throw new Error(data.detail || 'Export failed');
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = `${filename}.${format}`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setExportError(e instanceof Error ? e.message : 'Export failed. Please retry.');
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="flex items-center gap-2 flex-wrap">
      <button
        type="button"
        disabled={!rows.length || exporting}
        onClick={() => downloadRows(filename, rows, columns)}
        className="px-3 py-1.5 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50"
      >
        <Download className="w-3.5 h-3.5 text-primary" />
        <span>Export CSV</span>
      </button>
      <button
        type="button"
        disabled={!rows.length || exporting}
        onClick={() => void exportReport('xlsx')}
        className="px-3 py-1.5 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50"
      >
        <span>Excel</span>
      </button>
      <button
        type="button"
        disabled={!rows.length || exporting}
        onClick={() => void exportReport('pdf')}
        className="px-3 py-1.5 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50"
      >
        <span>PDF</span>
      </button>
      {exportError && <p role="alert" className="text-xs text-destructive font-semibold">{exportError}</p>}
      {exporting && <p role="status" className="text-xs text-muted-foreground animate-pulse">Preparing filtered report...</p>}
    </div>
  );
}

export function StudioResultsTable<T>({
  title,
  rows,
  columns,
  filename,
  initialSort,
  emptyMessage = 'No results yet.',
}: {
  title: string;
  rows: T[];
  columns: ResultColumn<T>[];
  filename: string;
  initialSort?: string;
  emptyMessage?: string;
}) {
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState(initialSort || columns[0]?.key || '');
  const [descending, setDescending] = useState(false);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(15);

  const filtered = useMemo(() => {
    const q = query.trim().toLocaleLowerCase();
    const column = columns.find((c) => c.key === sort);
    return rows
      .map((row, index) => ({ row, index }))
      .filter(({ row }) => !q || columns.some((c) => String(c.value(row)).toLocaleLowerCase().includes(q)))
      .sort((a, b) => {
        if (!column) return a.index - b.index;
        const getSortValue = column.sortValue || column.value;
        const x = getSortValue(a.row);
        const y = getSortValue(b.row);
        const diff =
          typeof x === 'number' && typeof y === 'number'
            ? x - y
            : String(x).localeCompare(String(y), undefined, { numeric: true });
        return (descending ? -diff : diff) || a.index - b.index;
      })
      .map(({ row }) => row);
  }, [rows, columns, query, sort, descending]);

  const pages = Math.max(1, Math.ceil(filtered.length / size));
  const current = Math.min(page, pages);

  return (
    <section className="space-y-4 font-sans text-xs" aria-label={title}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-border">
        <div>
          <h3 className="text-sm font-black text-foreground tracking-tight">{title}</h3>
          <p className="text-xs text-muted-foreground mt-0.5">
            {filtered.length} of {rows.length} records · export includes all filtered rows
          </p>
        </div>
        <StudioExportActions title={title} filename={filename} rows={filtered} columns={columns} />
      </div>

      <div className="flex flex-wrap items-center gap-2.5 p-2.5 bg-muted/30 rounded-2xl border border-border">
        <div className="relative flex-1 min-w-[200px] max-w-sm">
          <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground pointer-events-none" />
          <span className="sr-only">Search {title}</span>
          <input
            placeholder={`Search ${title.toLowerCase()}…`}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
            className="w-full !pl-8 !pr-3 py-1.5 rounded-xl border border-border bg-card text-foreground text-xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary shadow-2xs placeholder:text-muted-foreground/70"
          />
        </div>

        {query && (
          <button
            type="button"
            aria-label="Clear search"
            onClick={() => {
              setQuery('');
              setPage(1);
            }}
            className="px-3 py-1.5 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1 cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
            <span>Clear search</span>
          </button>
        )}

        <div className="flex items-center gap-2 ml-auto shrink-0">
          <label htmlFor={`rows-${filename}`} className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground whitespace-nowrap">Rows</label>
          <select
            id={`rows-${filename}`}
            aria-label={`Rows per page for ${title}`}
            value={size}
            onChange={(e) => {
              setSize(Number(e.target.value));
              setPage(1);
            }}
            className="px-2.5 py-1.5 rounded-xl border border-border bg-card text-foreground text-xs font-bold outline-none cursor-pointer shadow-2xs"
          >
            <option value="15">15</option>
            <option value="30">30</option>
            <option value="100">100</option>
          </select>
        </div>
      </div>

      <div className="border border-border rounded-2xl overflow-hidden bg-card shadow-2xs">
        <div className="overflow-x-auto max-h-[540px] overflow-y-auto custom-scrollbar">
          <table className="w-full text-left border-collapse">
            <caption className="sr-only">{title}. Select column headings to sort.</caption>
            <thead className="sticky top-0 z-10 bg-muted/80 backdrop-blur-xs text-[10.5px] font-black uppercase tracking-wider text-muted-foreground border-b border-border">
              <tr>
                {columns.map((c) => (
                  <th
                    key={c.key}
                    scope="col"
                    aria-sort={sort === c.key ? (descending ? 'descending' : 'ascending') : undefined}
                    className="py-2.5 px-3.5"
                  >
                    <button
                      type="button"
                      onClick={() => {
                        setDescending(sort === c.key ? !descending : false);
                        setSort(c.key);
                        setPage(1);
                      }}
                      className="inline-flex items-center gap-1 font-black text-muted-foreground hover:text-foreground transition-colors cursor-pointer"
                    >
                      <span>{c.label}</span>
                      {sort === c.key &&
                        (descending ? <ArrowDown className="w-3 h-3 text-primary" /> : <ArrowUp className="w-3 h-3 text-primary" />)}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {filtered.slice((current - 1) * size, current * size).map((row, index) => (
                <tr key={index} className="hover:bg-muted/30 transition-colors">
                  {columns.map((c) => (
                    <td key={c.key} className="py-2.5 px-3.5 text-foreground text-xs font-medium">
                      {c.render ? c.render(row) : c.value(row)}
                    </td>
                  ))}
                </tr>
              ))}
              {!filtered.length && (
                <tr>
                  <td colSpan={columns.length} className="py-8 text-center text-muted-foreground">
                    {query ? 'No matching records. Clear search to see all results.' : emptyMessage}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="flex items-center justify-between gap-3 pt-2 text-xs text-muted-foreground">
        <span>
          Page {current} of {pages} ({filtered.length} total rows)
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={current <= 1}
            onClick={() => setPage(current - 1)}
            className="px-3 py-1.5 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1 disabled:opacity-40 cursor-pointer"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
            <span>Previous</span>
          </button>
          <button
            type="button"
            disabled={current >= pages}
            onClick={() => setPage(current + 1)}
            className="px-3 py-1.5 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1 disabled:opacity-40 cursor-pointer"
          >
            <span>Next</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </section>
  );
}
