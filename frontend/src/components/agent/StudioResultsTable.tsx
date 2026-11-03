'use client';

import { useMemo, useState, type ReactNode } from 'react';
import { getApiBaseUrl } from '@/lib/api';
import { ArrowDown, ArrowUp, Download, Search } from 'lucide-react';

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

export function StudioExportActions<T>({title,filename,rows,columns}:{title:string;filename:string;rows:T[];columns:ResultColumn<T>[]}){
  const [exporting,setExporting]=useState(false);
  const [exportError,setExportError]=useState('');
  const exportReport=async(format:'xlsx'|'pdf')=>{
    setExporting(true);setExportError('');
    try {
      const response=await fetch(`${getApiBaseUrl()}/api/v1/agent/reports/export`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({title,format,headers:columns.map(c=>c.label),rows:rows.map(row=>columns.map(c=>c.value(row)))})});
      if(!response.ok){const data: {detail?:string}=await response.json();throw new Error(data.detail || 'Export failed');}
      const url=URL.createObjectURL(await response.blob());const link=document.createElement('a');link.href=url;link.download=`${filename}.${format}`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){setExportError(e instanceof Error?e.message:'Export failed. Please retry.');}finally{setExporting(false);}
  };
  return <div className="studio-toolbar">
    <button className="studio-button" disabled={!rows.length||exporting} onClick={()=>downloadRows(filename,rows,columns)}><Download size={16}/>Export CSV</button>
    <button className="studio-button" disabled={!rows.length||exporting} onClick={()=>void exportReport('xlsx')}>Excel</button>
    <button className="studio-button" disabled={!rows.length||exporting} onClick={()=>void exportReport('pdf')}>PDF</button>
    {exportError&&<p role="alert" className="studio-error">{exportError}</p>}
    {exporting&&<p role="status">Preparing filtered report...</p>}
  </div>;
}

export function StudioResultsTable<T>({ title, rows, columns, filename, initialSort, emptyMessage = 'No results yet.' }: {
  title: string; rows: T[]; columns: ResultColumn<T>[]; filename: string; initialSort?: string; emptyMessage?: string;
}) {
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState(initialSort || columns[0]?.key || '');
  const [descending, setDescending] = useState(false);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(15);
  const filtered = useMemo(() => {
    const q = query.trim().toLocaleLowerCase();
    const column = columns.find(c => c.key === sort);
    return rows.map((row, index) => ({ row, index })).filter(({ row }) => !q || columns.some(c => String(c.value(row)).toLocaleLowerCase().includes(q)))
      .sort((a, b) => {
        if (!column) return a.index - b.index;
        const getSortValue=column.sortValue || column.value;
        const x = getSortValue(a.row), y = getSortValue(b.row);
        const diff = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true });
        return (descending ? -diff : diff) || a.index - b.index;
      }).map(({ row }) => row);
  }, [rows, columns, query, sort, descending]);
  const pages = Math.max(1, Math.ceil(filtered.length / size));
  const current = Math.min(page, pages);
  return <section className="studio-results" aria-label={title}>
    <div className="studio-workspace-heading"><div><h3>{title}</h3><p className="studio-muted">{filtered.length} of {rows.length} records · export includes all filtered rows</p></div>
      <StudioExportActions title={title} filename={filename} rows={filtered} columns={columns}/></div>
    <div className="studio-toolbar"><label className="studio-result-search"><Search size={17} /><span className="sr-only">Search {title}</span><input placeholder={`Search ${title.toLowerCase()}…`} value={query} onChange={e => { setQuery(e.target.value); setPage(1); }} /></label>
      {query && <button className="studio-button" onClick={() => { setQuery(''); setPage(1); }}>Clear search</button>}
      <label className="studio-result-size">Rows <select aria-label={`Rows per page for ${title}`} value={size} onChange={e => { setSize(Number(e.target.value)); setPage(1); }}><option>15</option><option>30</option><option>100</option></select></label></div>
    <div className="studio-table-scroll"><table className="studio-data-table"><caption className="sr-only">{title}. Select column headings to sort.</caption><thead><tr>{columns.map(c => <th key={c.key} scope="col" aria-sort={sort === c.key ? descending ? 'descending' : 'ascending' : undefined}><button onClick={() => { setDescending(sort === c.key ? !descending : false); setSort(c.key); setPage(1); }}>{c.label}{sort === c.key && (descending ? <ArrowDown size={13} /> : <ArrowUp size={13} />)}</button></th>)}</tr></thead><tbody>
      {filtered.slice((current - 1) * size, current * size).map((row, index) => <tr key={index}>{columns.map(c => <td key={c.key}>{c.render ? c.render(row) : c.value(row)}</td>)}</tr>)}
      {!filtered.length && <tr><td colSpan={columns.length}>{query ? 'No matching records. Clear search to see all results.' : emptyMessage}</td></tr>}
    </tbody></table></div>
    <div className="studio-pagination"><span>Page {current} of {pages}</span><button className="studio-button" disabled={current <= 1} onClick={() => setPage(current - 1)}>Previous</button><button className="studio-button" disabled={current >= pages} onClick={() => setPage(current + 1)}>Next</button></div>
  </section>;
}
