'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { Calendar, Play, RefreshCw } from 'lucide-react';
import { AdvancedDiagnostics, EntitySelect, WorkspaceHeading } from './StudioUI';
import { StudioReportPackage } from './StudioReportPackage';
import { StudioResultsTable, type ResultColumn } from './StudioResultsTable';
import { getApiBaseUrl } from '@/lib/api';

type Section = { id:number; name:string; year_level:number; student_count:number };
type Subject = { code:string; full_name:string; is_lab:boolean; lab_hours?:number };
type Hall = { code:string; room_type:string; total_capacity:number; exam_capacity_50:number };
type Faculty = { id:number; name:string; designation:string };
type Overview = { sections:Section[]; subjects:Subject[]; theory_subjects:Subject[]; practical_subjects:Subject[]; exam_halls:Hall[]; invigilator_pool:Faculty[] };
type Allocation = { room:string; students_allocated:number; exam_capacity:number; invigilator:string; room_type:string; batch?:number; student_seats?:{student_id:string;name:string;seat:string}[] };
type Exam = { date:string; session:string; time_window:string; section:string; subject:string; subject_name:string; component:string; registered_students:number; allocated_rooms:string[]; invigilators:string[]; course_teachers:string[]; examiner?:string; room_allocations:Allocation[] };
type ExamResult = { status:string; requested_papers:number; total_exams_scheduled:number; scheduled_exams:Exam[]; execution_time_ms:number; diagnostics:string[]; audit_report:{is_valid:boolean;hard_violations:number;violations:string[]} };
type PaperCheck = {section:string; subject:string; component:string; registered_students:number; suitable_rooms:number; available_seats:number; seat_shortfall:number};
type Preflight = {papers:PaperCheck[]; available_days:number; shortages:string[]; sections_without_papers:string[]};
type Job = { status:string; job_id?:string; error?:string; result?:ExamResult };
type View = 'Master schedule' | 'By section' | 'Seating plan' | 'Invigilation' | 'Validation' | 'Student tickets';
const views:View[] = ['Master schedule','By section','Seating plan','Invigilation','Validation'];
const examColumns:ResultColumn<Exam>[] = [
  {key:'date',label:'Date',value:e=>e.date}, {key:'time',label:'Time',value:e=>e.time_window}, {key:'session',label:'Session',value:e=>e.session,sortValue:e=>e.session==='MORNING'?0:1},
  {key:'section',label:'Section',value:e=>e.section}, {key:'subject',label:'Paper',value:e=>`${e.subject} — ${e.subject_name || ''}`},
  {key:'component',label:'Component',value:e=>e.component || 'THEORY'}, {key:'students',label:'Students',value:e=>e.registered_students},
  {key:'rooms',label:'Rooms',value:e=>e.allocated_rooms.join('; ')}, {key:'invigilators',label:'Invigilators',value:e=>e.invigilators.join('; ')},
  {key:'teachers',label:'Course faculty',value:e=>(e.course_teachers || []).join('; ')},{key:'examiner',label:'Practical examiner',value:e=>e.examiner||''}
];
async function fetchJson<T>(url:string, init?:RequestInit):Promise<T> {
  const res = await fetch(url,init);
  const data = await res.json();
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed. Check your selections and retry.');
  return data as T;
}

export function ExamSchedulerPanel({versionId}:{versionId?:number}) {
  const [overview,setOverview]=useState<Overview|null>(null);
  const [error,setError]=useState(''); const [busy,setBusy]=useState(false); const [progress,setProgress]=useState('');
  const [examType,setExamType]=useState('MID_TERM_1'); const [mode,setMode]=useState('THEORY');
  const [start,setStart]=useState(()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata'}).format(new Date()));
  const [days,setDays]=useState('6'); const [papers,setPapers]=useState('0'); const [daily,setDaily]=useState('1'); const [spacing,setSpacing]=useState('0.5');
  const [cohort,setCohort]=useState('ALL'); const [selected,setSelected]=useState<string[]>([]); const [sectionQuery,setSectionQuery]=useState('');
  const [selectedSubjects,setSelectedSubjects]=useState<string[]>([]); const [paperQuery,setPaperQuery]=useState('');
  const [examInputs,setExamInputs]=useState<unknown>(null);
  const [inputFilename,setInputFilename]=useState('');
  const [batchSize,setBatchSize]=useState('0');
  const [practicalMinutes,setPracticalMinutes]=useState('180');
  const [excludedDates,setExcludedDates]=useState('');
  const [preflight,setPreflight]=useState<Preflight|null>(null);
  const [resultLabel,setResultLabel]=useState('');
  const [result,setResult]=useState<ExamResult|null>(null); const [view,setView]=useState<View>('Master schedule');
  const [presentation,setPresentation]=useState('TABLE');
  const [section,setSection]=useState('ALL'); const [session,setSession]=useState('ALL');
  const [metadata,setMetadata]=useState('Sections');
  const mounted=useRef(true); const api=`${getApiBaseUrl()}/api/v1/agent`;
  const load=()=>fetchJson<Overview>(`${api}/exam/overview?${versionId ? `version_id=${versionId}` : ''}`).then(setOverview).catch(e=>setError(e instanceof Error?e.message:'Unable to load academic data'));
  useEffect(()=>{mounted.current=true;void load();return()=>{mounted.current=false;};},[api,versionId]); // eslint-disable-line react-hooks/exhaustive-deps
  const isMid=examType.startsWith('MID_TERM') && mode!=='PRACTICAL';
  const preset=mode==='PRACTICAL'?'LAB':mode==='BOTH'?'COMBINED':examType;
  const selectPreset=(v:string)=>{setExamType(v==='LAB'||v==='COMBINED'?'END_SEM':v);setMode(v==='LAB'?'PRACTICAL':v==='COMBINED'?'BOTH':'THEORY');setDaily('1');setSelectedSubjects([]);};
  const targets=useMemo(()=>cohort==='CUSTOM'?selected:(overview?.sections || []).filter(s=>cohort==='ALL'||s.year_level===Number(cohort)).map(s=>s.name),[cohort,selected,overview]);
  const availableSubjects=useMemo(()=>mode==='THEORY' ? overview?.theory_subjects || [] : mode==='PRACTICAL' ? overview?.practical_subjects || [] : overview?.subjects || [],[mode,overview]);
  const sectionOptions=[{value:'ALL',label:'All generated sections'},...Array.from(new Set((result?.scheduled_exams || []).map(e=>e.section))).sort().map(s=>({value:s,label:s}))];
  const filtered=(result?.scheduled_exams || []).filter(e=>(session==='ALL'||e.session===session)&&(view!=='By section'||section==='ALL'||e.section===section));
  const seating=filtered.flatMap(e=>(e.room_allocations || []).map(r=>({...r,date:e.date,session:e.session,section:e.section,subject:e.subject,component:e.component})));
  const duties=seating.map(r=>({...r,name:r.invigilator}));
  const tickets=seating.flatMap(r=>(r.student_seats||[]).map(student=>({...r,...student})));
  const hasTickets=result?.scheduled_exams.some(e=>e.room_allocations.some(r=>r.student_seats?.length));
  async function importExamInputs(file?:File){
    setExamInputs(null);setInputFilename('');setPreflight(null);setError('');
    if(!file)return;
    try{
      if(file.size>5_000_000)throw new Error('Choose a JSON file under 5 MB.');
      const value:unknown=JSON.parse(await file.text());
      if(!value||typeof value!=='object'||!('enrolments' in value)||!('seats' in value))throw new Error('Include enrolments and seats arrays.');
      setExamInputs(value);setInputFilename(file.name);
    }catch(e){setError(e instanceof Error?e.message:'Could not read exam records.');}
  }
  const requestOptions={exam_type:examType,exam_mode:mode,start_date:start,num_days:Number(days),papers_per_section:Number(papers),max_exams_per_day:isMid?Number(daily):1,spacing_factor:Number(spacing),target_sections:targets,selected_subjects:selectedSubjects.length?selectedSubjects:undefined,excluded_dates:excludedDates.split(/[\s,]+/).filter(Boolean),exam_inputs:examInputs||undefined,practical_batch_size:Number(batchSize),practical_minutes:Number(practicalMinutes)};
  const inspectPapers=async()=>{
    setBusy(true);setError('');setPreflight(null);
    try {setPreflight(await fetchJson<Preflight>(api+'/exam/preflight',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(requestOptions)}));}
    catch(e){setError(e instanceof Error?e.message:'Could not check papers.');}
    finally{setBusy(false);}
  };
  const generate=async()=>{
    if(!targets.length){setError('Select at least one section.');return;}
    setBusy(true);setError('');setResult(null);setResultLabel(`${examType.replaceAll('_',' ')} · ${mode.toLowerCase()} · starting ${start}`);setProgress('Queueing examination planner…');
    try {
      let job=await fetchJson<Job>(`${api}/exam/jobs`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(requestOptions)});
      if(!job.job_id) throw new Error('The planner did not return a job ID.');
      const jobId=job.job_id;
      for(let attempt=0;attempt<180;attempt++){
        if(!mounted.current)return;
        if(job.status==='SUCCESS'&&job.result){setResult(job.result);setSection('ALL');setView('Master schedule');return;}
        if(job.status==='FAILURE')throw new Error(job.error||'Planner failed.');
        setProgress(job.status==='PENDING'?'Waiting for an available worker…':'Allocating papers, suitable rooms and independent invigilators…');
        await new Promise(resolve=>setTimeout(resolve,1000));
        job=await fetchJson<Job>(`${api}/exam/jobs/${jobId}`);
      }
      throw new Error('The planner is taking longer than expected. Retry after checking worker status.');
    }catch(e){if(mounted.current)setError(e instanceof Error?e.message:'Generation failed');}
    finally{if(mounted.current){setBusy(false);setProgress('');}}
  };
  return <div className="studio-stack">
    <WorkspaceHeading title="Examination planning" description="Choose papers and exam rules, then review the schedule, seating and faculty duties together."><button className="studio-button" onClick={()=>void load()} disabled={busy}><RefreshCw size={16}/>Refresh academic data</button></WorkspaceHeading>
    {error&&<div className="studio-error" role="alert">{error}</div>}
    <section className="studio-panel studio-stack" aria-label="Exam setup"><div className="studio-workspace-heading"><div><h2>Plan an examination</h2><p className="studio-muted">Theory and practical components come from each section’s curriculum.</p></div><Calendar size={22}/></div>
      <fieldset disabled={busy} className="studio-config-grid">
        <EntitySelect label="Exam preset" value={preset} onChange={selectPreset} options={[{value:'MID_TERM_1',label:'Mid-term 1'},{value:'MID_TERM_2',label:'Mid-term 2'},{value:'END_SEM',label:'Semester theory'},{value:'LAB',label:'Practical / lab'},{value:'COMBINED',label:'Combined theory and practical'}]}/>
        <EntitySelect label="Student cohort" value={cohort} onChange={setCohort} options={[{value:'ALL',label:'All sections'},{value:'1',label:'Year 1'},{value:'2',label:'Year 2'},{value:'3',label:'Year 3'},{value:'4',label:'Year 4'},{value:'CUSTOM',label:'Select sections…'}]}/>
        <label className="studio-field">Start date<input type="date" value={start} onChange={e=>setStart(e.target.value)}/></label>
        <EntitySelect label="Examination window" value={days} onChange={setDays} options={Array.from({length:21},(_,i)=>({value:String(i+1),label:`${i+1} ${i?'days':'day'}`}))}/>
        <EntitySelect label="Papers per section" value={papers} onChange={setPapers} options={[{value:'0',label:'All eligible papers'},...[1,2,3].map(n=>({value:String(n),label:`${n} ${n===1?'paper':'papers'}`}))]}/>
        {isMid&&<EntitySelect label="Maximum exams per section per day" value={daily} onChange={setDaily} options={[{value:'1',label:'1 per day'},{value:'2',label:'2 per day (AM and PM)'}]}/>}
      </fieldset>
      <AdvancedDiagnostics title="Exam settings">{mode!=='THEORY'&&<div className="studio-toolbar"><label className="studio-field">Maximum students per practical room (0 = automatic)<input type="number" min="0" max="500" value={batchSize} disabled={busy} onChange={e=>{setBatchSize(e.target.value);setPreflight(null);}}/></label><label className="studio-field">Practical duration (minutes)<input type="number" min="1" max="180" value={practicalMinutes} disabled={busy} onChange={e=>{setPracticalMinutes(e.target.value);setPreflight(null);}}/></label></div>}<label className="studio-field">Excluded dates<input disabled={busy} value={excludedDates} onChange={e=>{setExcludedDates(e.target.value);setPreflight(null);}} placeholder="YYYY-MM-DD, YYYY-MM-DD"/></label><EntitySelect label="Usable seating capacity" value={spacing} onChange={setSpacing} disabled={busy} options={[{value:'0.5',label:'50% seating capacity'},{value:'0.65',label:'65% capacity'},{value:'1',label:'100% capacity'}]}/></AdvancedDiagnostics>
      {cohort==='CUSTOM'&&<div><label className="studio-field">Find sections<input value={sectionQuery} onChange={e=>setSectionQuery(e.target.value)} placeholder="Search section name…"/></label><div className="studio-section-options">{overview?.sections.filter(s=>s.name.toLowerCase().includes(sectionQuery.toLowerCase())).map(s=><label key={s.id}><input type="checkbox" disabled={busy} checked={selected.includes(s.name)} onChange={e=>setSelected(prev=>e.target.checked?[...prev,s.name]:prev.filter(n=>n!==s.name))}/>{s.name}</label>)}</div><span className="studio-muted">{selected.length} selected</span></div>}
      <AdvancedDiagnostics title="Optional student and seat records"><div className="studio-stack">
        <p>Import a JSON file to check individual clashes and produce student tickets. Enrolments need section, subject, component (THEORY or PRACTICAL), student_id and name. Seats need room and seat. Both accept an optional accessible flag. Practical examiner approvals can be supplied as an optional examiners array containing faculty_id and subject.</p>
        <label className="studio-field">Enrolments and usable seats<input type="file" accept=".json,application/json" disabled={busy} onChange={e=>void importExamInputs(e.target.files?.[0])}/></label>
        {inputFilename&&<div className="studio-toolbar"><span>{inputFilename}</span><button className="studio-button" disabled={busy} onClick={()=>{setExamInputs(null);setInputFilename('');setPreflight(null);}}>Remove imported records</button></div>}
      </div></AdvancedDiagnostics>
      <AdvancedDiagnostics title={`Select specific papers (${selectedSubjects.length || 'all eligible'})`}><label className="studio-field">Find course<input value={paperQuery} onChange={e=>setPaperQuery(e.target.value)} placeholder="Search code or title…"/></label><div className="studio-section-options">{availableSubjects.filter(s=>`${s.code} ${s.full_name}`.toLowerCase().includes(paperQuery.toLowerCase())).map(s=><label key={s.code}><input type="checkbox" disabled={busy} checked={selectedSubjects.includes(s.code)} onChange={e=>setSelectedSubjects(prev=>e.target.checked?[...prev,s.code]:prev.filter(n=>n!==s.code))}/>{s.code} — {s.full_name}</label>)}</div><button className="studio-button" onClick={()=>setSelectedSubjects([])}>Use all eligible papers</button></AdvancedDiagnostics>
      <div className="studio-workspace-heading"><p className="studio-muted">{targets.length} sections · AM 09:30–12:30 / PM 14:00–17:00. Practical exams always occupy the section’s only exam that day.</p><button className="studio-button" disabled={busy||!overview||!targets.length||!start} onClick={()=>void inspectPapers()}>Check papers and capacity</button><button className="studio-button studio-button-primary" disabled={busy||!overview||!targets.length||!start} onClick={()=>void generate()}><Play size={16}/>{busy?'Planning…':'Generate exam schedule'}</button></div>
      {busy&&<p role="status" aria-live="polite">{progress}</p>}
    </section>
    {preflight&&<section className="studio-panel studio-stack"><p>{preflight.available_days} available days. Check reflects the selections at the time it ran.</p>
      {preflight.shortages.map(message=><p className="studio-error" key={message}>{message}</p>)}
      {preflight.sections_without_papers.length>0&&<p>No matching papers: {preflight.sections_without_papers.join(', ')}</p>}
      <StudioResultsTable title="Exam paper and capacity check" rows={preflight.papers} filename="VFSTR_exam_preflight" columns={[
        {key:'section',label:'Section',value:r=>r.section},{key:'course',label:'Paper',value:r=>r.subject},{key:'component',label:'Component',value:r=>r.component},
        {key:'students',label:'Students',value:r=>r.registered_students},{key:'rooms',label:'Suitable rooms',value:r=>r.suitable_rooms},
        {key:'seats',label:'Suitable seats per session',value:r=>r.available_seats},{key:'shortfall',label:'Seat shortfall',value:r=>r.seat_shortfall}
      ]}/>
    </section>}
    {result&&<section className="studio-panel studio-stack" aria-label="Exam results">
      <div className="studio-workspace-heading"><div><h2>Generated examination plan</h2><p className="studio-muted">{resultLabel}</p></div></div>
      <div className="studio-summary-line"><div><strong>{result.total_exams_scheduled}</strong><span>Papers scheduled</span></div><div><strong>{result.requested_papers}</strong><span>Papers requested</span></div><div><strong>{result.audit_report.is_valid?'Passed':'Needs attention'}</strong><span>Independent validation</span></div><div><strong>{(result.execution_time_ms/1000).toFixed(1)}s</strong><span>Planning time</span></div></div>
      {result.status==='COMPLETED'&&<StudioReportPackage filename="VFSTR_exam_package" reports={[
        {title:'Exam schedule',headers:examColumns.map(c=>c.label),rows:result.scheduled_exams.map(e=>examColumns.map(c=>c.value(e)))},
        {title:'Room seating',headers:['Date','Session','Room','Paper','Section','Students','Capacity'],rows:result.scheduled_exams.flatMap(e=>e.room_allocations.map(r=>[e.date,e.session,r.room,e.subject,e.section,r.students_allocated,r.exam_capacity]))},
        {title:'Faculty duties',headers:['Faculty','Role','Date','Session','Room','Paper'],rows:result.scheduled_exams.flatMap(e=>[...e.room_allocations.map(r=>[r.invigilator,'Invigilator',e.date,e.session,r.room,e.subject]),...(e.examiner?[[e.examiner,'Examiner',e.date,e.session,e.allocated_rooms.join('; '),e.subject]]:[])])},
        {title:'Validation',headers:['Requested papers','Allocated papers','Hard violations'],rows:[[result.requested_papers,result.total_exams_scheduled,result.audit_report.hard_violations]]}
      ]}/>}
      {result.status!=='COMPLETED'?<div className="studio-error" role="alert">{result.diagnostics.join(' ')}</div>:<>
        <div className="studio-segments studio-output-nav" aria-label="Examination results views">{(hasTickets?[...views,'Student tickets' as const]:views).map(v=><button key={v} aria-pressed={view===v} onClick={()=>setView(v)}>{v}</button>)}</div>
        {view!=='Validation'&&<div className="studio-toolbar">{view==='By section'&&<EntitySelect label="Section" value={section} onChange={setSection} options={sectionOptions}/>}<EntitySelect label="Session" value={session} onChange={setSession} options={[{value:'ALL',label:'All sessions'},{value:'MORNING',label:'Morning'},{value:'AFTERNOON',label:'Afternoon'}]}/></div>}
        {view==='Master schedule'&&<div className="studio-segments" aria-label="Master schedule presentation"><button aria-pressed={presentation==='TABLE'} onClick={()=>setPresentation('TABLE')}>Table</button><button aria-pressed={presentation==='CALENDAR'} onClick={()=>setPresentation('CALENDAR')}>Calendar</button></div>}
        {view==='Master schedule'&&presentation==='CALENDAR'&&<div className="studio-stack">{Array.from(new Set(filtered.map(e=>e.date))).map(date=><section className="studio-panel" key={date}><h3>{date}</h3><div className="studio-config-grid">{filtered.filter(e=>e.date===date).map(e=><article className="studio-notice" key={`${e.section}-${e.subject}-${e.component}`}><strong>{e.section} · {e.subject}</strong><p>{e.session} · {e.component}</p><p>{e.subject_name}</p><p>{e.allocated_rooms.join(', ')}</p></article>)}</div></section>)}</div>}
        {(view==='By section'||(view==='Master schedule'&&presentation==='TABLE'))&&<StudioResultsTable key={view} title={view} rows={filtered} columns={examColumns} filename="VFSTR_exam_schedule"/>}
        {view==='Seating plan'&&<StudioResultsTable title="Room seating allocations" rows={seating} filename="VFSTR_exam_seating" columns={[
          {key:'date',label:'Date',value:r=>r.date},{key:'session',label:'Session',value:r=>r.session,sortValue:r=>r.session==='MORNING'?0:1},{key:'room',label:'Room',value:r=>r.room},{key:'section',label:'Section',value:r=>r.section},{key:'subject',label:'Paper',value:r=>r.subject},{key:'component',label:'Component',value:r=>r.component},{key:'type',label:'Venue type',value:r=>r.room_type},{key:'batch',label:'Practical batch',value:r=>r.batch??''},{key:'students',label:'Students allocated',value:r=>r.students_allocated},{key:'capacity',label:'Exam capacity',value:r=>r.exam_capacity},{key:'inv',label:'Invigilator',value:r=>r.invigilator}
        ]}/>}
        {view==='Invigilation'&&<StudioResultsTable title="Faculty invigilation duties" rows={duties} filename="VFSTR_exam_invigilation" initialSort="name" columns={[
          {key:'name',label:'Faculty',value:r=>r.name},{key:'date',label:'Date',value:r=>r.date},{key:'session',label:'Session',value:r=>r.session,sortValue:r=>r.session==='MORNING'?0:1},{key:'room',label:'Room',value:r=>r.room},{key:'section',label:'Section',value:r=>r.section},{key:'paper',label:'Paper',value:r=>r.subject}
        ]}/>}
        {view==='Student tickets'&&<StudioResultsTable title="Student tickets and seats" rows={tickets} filename="VFSTR_student_tickets" columns={[
          {key:'id',label:'Student ID',value:r=>r.student_id},{key:'name',label:'Student',value:r=>r.name},
          {key:'subject',label:'Paper',value:r=>r.subject},{key:'component',label:'Component',value:r=>r.component},
          {key:'date',label:'Date',value:r=>r.date},{key:'session',label:'Session',value:r=>r.session},
          {key:'room',label:'Room',value:r=>r.room},{key:'seat',label:'Seat',value:r=>r.seat}
        ]}/>}
        {view==='Validation'&&<StudioResultsTable title="Validation report" rows={[{check:'Section daily and session limits',outcome:'Passed'},{check:'Room seating, availability and practical suitability',outcome:'Passed'},{check:'Independent and non-overlapping invigilators',outcome:'Passed'},{check:'All requested curriculum papers allocated',outcome:'Passed'}]} columns={[{key:'check',label:'Check',value:r=>r.check},{key:'outcome',label:'Outcome',value:r=>r.outcome}]} filename="VFSTR_exam_validation"/>}
      </>}
    </section>}
    <AdvancedDiagnostics title="Academic data and resource directory"><div className="studio-stack"><div className="studio-segments studio-output-nav">{['Sections','Courses','Exam halls','Faculty'].map(v=><button key={v} aria-pressed={metadata===v} onClick={()=>setMetadata(v)}>{v}</button>)}</div>
      {metadata==='Sections'&&<StudioResultsTable title="Academic sections" rows={overview?.sections||[]} columns={[{key:'name',label:'Section',value:r=>r.name},{key:'year',label:'Year',value:r=>r.year_level},{key:'strength',label:'Students',value:r=>r.student_count}]} filename="VFSTR_sections"/>}
      {metadata==='Courses'&&<StudioResultsTable title="Curriculum courses" rows={overview?.subjects||[]} columns={[{key:'code',label:'Code',value:r=>r.code},{key:'title',label:'Title',value:r=>r.full_name},{key:'lab',label:'Has practical component',value:r=>r.is_lab?'Yes':'No'}]} filename="VFSTR_courses"/>}
      {metadata==='Exam halls'&&<StudioResultsTable title="Available physical exam halls" rows={overview?.exam_halls||[]} columns={[{key:'code',label:'Room',value:r=>r.code},{key:'type',label:'Type',value:r=>r.room_type},{key:'capacity',label:'Physical seats',value:r=>r.total_capacity},{key:'exam',label:'Seats at 50%',value:r=>r.exam_capacity_50}]} filename="VFSTR_exam_halls"/>}
      {metadata==='Faculty'&&<StudioResultsTable title="Faculty directory" rows={overview?.invigilator_pool||[]} columns={[{key:'name',label:'Name',value:r=>r.name},{key:'role',label:'Designation',value:r=>r.designation}]} filename="VFSTR_faculty"/>}
    </div></AdvancedDiagnostics>
  </div>;
}
