'use client';
import { downloadRows, StudioResultsTable, type ResultColumn } from './StudioResultsTable';
import { StudioReportPackage } from './StudioReportPackage';
import type { TimetableSlot } from './drills/types';

export const timetableColumns:ResultColumn<TimetableSlot>[] = [
  {key:'section',label:'Section',value:r=>r.section}, {key:'day',label:'Day',value:r=>r.day,sortValue:r=>['MON','TUE','WED','THU','FRI','SAT'].indexOf(r.day)},
  {key:'period',label:'Period',value:r=>Number(r.period)}, {key:'subject',label:'Subject',value:r=>r.subject},
  {key:'room',label:'Room',value:r=>r.room}, {key:'faculty',label:'Faculty',value:r=>Array.isArray(r.facultyNames)?r.facultyNames.join('; '):Array.isArray(r.faculty)?r.faculty.join('; '):r.faculty || r.facultyName || ''},
  {key:'type',label:'Class type',value:r=>r.type || r.entry_type || ''}
];
export function TimetableExport({entries,label='Export assignments CSV',filename='VFSTR_assignments'}:{entries:TimetableSlot[];label?:string;filename?:string}) {
  return <button className="studio-button" disabled={!entries.length} onClick={()=>downloadRows(filename,entries,timetableColumns)}>{label} ({entries.length})</button>;
}
export function TimetableResults({entries}:{entries:TimetableSlot[]}) {
  return <StudioResultsTable title="Timetable assignments" rows={entries} columns={timetableColumns} filename="VFSTR_timetable_assignments"/>;
}

export function TimetableReportPackage({entries}:{entries:TimetableSlot[]}){
  const headers=timetableColumns.map(c=>c.label);
  const reports=entries.length?['section','room','faculty'].map(key=>{
    const column=timetableColumns.find(c=>c.key===key);
    const sorted=[...entries].sort((a,b)=>String(column?.value(a)??'').localeCompare(String(column?.value(b)??''),undefined,{numeric:true}));
    return {title:'Timetable by '+key,headers,rows:sorted.map(row=>timetableColumns.map(c=>c.value(row)))};
  }):[];
  return <StudioReportPackage filename="VFSTR_timetable_package" reports={reports}/>;
}
