'use client';
import { authenticatedFetch } from '@/lib/auth';

import { useEffect, useMemo, useRef, useState } from 'react';
import { Calendar, Play, RefreshCw, SearchCheck, CheckCircle2, AlertTriangle, Layers, Clock, Users } from 'lucide-react';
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
type PaperCheck = {section:string; subject:string; component:string; registered_students:number; suitable_rooms:number; available_seats:number; seat_shortfall:number; approved_examiner_count?:number|null};
type Preflight = {papers:PaperCheck[]; available_days:number; shortages:string[]; sections_without_papers:string[]};
type Job = { status:string; job_id?:string; error?:string; result?:ExamResult };
type ExamRun = {id:number;job_id?:string;status:string;started_at?:string|null;completed_at?:string|null;config:Record<string,unknown>;error_message?:string|null;has_result:boolean};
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
  const res = await authenticatedFetch(url,init);
  const data = await res.json();
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed. Check your selections and retry.');
  return data as T;
}
const minuteOf=(value:string)=>{const [hours,minutes]=value.split(':').map(Number);return hours*60+minutes;};

export function ExamSchedulerPanel() {
  const [overview,setOverview]=useState<Overview|null>(null);
  const [runs,setRuns]=useState<ExamRun[]>([]);
  const [error,setError]=useState(''); const [busy,setBusy]=useState(false); const [progress,setProgress]=useState('');
  const [examType,setExamType]=useState('MID_TERM_1'); const [mode,setMode]=useState('THEORY');
  const [start,setStart]=useState(()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata'}).format(new Date()));
  const [days,setDays]=useState('6'); const [papers,setPapers]=useState('0');
  const [morningStart,setMorningStart]=useState('09:30'); const [morningEnd,setMorningEnd]=useState('12:30');
  const [afternoonStart,setAfternoonStart]=useState('13:30'); const [afternoonEnd,setAfternoonEnd]=useState('16:30');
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
  const load=async()=>{
    try {
      const [academic,history]=await Promise.all([
        fetchJson<Overview>(`${api}/exam/overview`),
        fetchJson<{runs:ExamRun[]}>(`${api}/exam/runs`),
      ]);
      setOverview(academic);setRuns(history.runs);
    } catch(e) {setError(e instanceof Error?e.message:'Unable to load examination data');}
  };
  useEffect(()=>{mounted.current=true;void load();return()=>{mounted.current=false;};},[api]); // eslint-disable-line react-hooks/exhaustive-deps
  const preset=mode==='PRACTICAL'?'LAB':mode==='BOTH'?'COMBINED':examType;
  const selectPreset=(v:string)=>{setExamType(v==='LAB'||v==='COMBINED'?'END_SEM':v);setMode(v==='LAB'?'PRACTICAL':v==='COMBINED'?'BOTH':'THEORY');setSelectedSubjects([]);};
  const targets=useMemo(()=>cohort==='CUSTOM'?selected:(overview?.sections || []).filter(s=>cohort==='ALL'||s.year_level===Number(cohort)).map(s=>s.name),[cohort,selected,overview]);
  const timeValues=[morningStart,morningEnd,afternoonStart,afternoonEnd];
  const timeValuesValid=timeValues.every(value=>/^\d{2}:\d{2}$/.test(value)&&minuteOf(value)%15===0);
  const timeWindowValid=timeValuesValid&&morningStart<morningEnd&&morningEnd<=afternoonStart&&afternoonStart<afternoonEnd;
  const practicalDurationValid=mode==='THEORY'||(Number(practicalMinutes)>=1&&Number(practicalMinutes)<=180&&Number(practicalMinutes)<=minuteOf(morningEnd)-minuteOf(morningStart)&&Number(practicalMinutes)<=minuteOf(afternoonEnd)-minuteOf(afternoonStart));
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
  const requestOptions={exam_type:examType,exam_mode:mode,start_date:start,num_days:Number(days),papers_per_section:Number(papers),max_exams_per_day:1,spacing_factor:0.5,target_sections:targets,selected_subjects:selectedSubjects.length?selectedSubjects:undefined,excluded_dates:excludedDates.split(/[\s,]+/).filter(Boolean),exam_inputs:examInputs||undefined,practical_batch_size:Number(batchSize),practical_minutes:Number(practicalMinutes),morning_start:morningStart,morning_end:morningEnd,afternoon_start:afternoonStart,afternoon_end:afternoonEnd};
  const inspectPapers=async()=>{
    setBusy(true);setError('');setPreflight(null);
    try {setPreflight(await fetchJson<Preflight>(api+'/exam/preflight',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(requestOptions)}));}
    catch(e){setError(e instanceof Error?e.message:'Could not check papers.');}
    finally{setBusy(false);}
  };
  const openRun=async(id:number)=>{
    setBusy(true);setError('');
    try {
      const saved=await fetchJson<{result:ExamResult|null;config:Record<string,unknown>;started_at?:string|null}>(`${api}/exam/runs/${id}`);
      if(!saved.result)throw new Error('This run has no completed result to reopen.');
      setResult(saved.result);setSection('ALL');setSession('ALL');setView('Master schedule');setPresentation('TABLE');
      setResultLabel(`${String(saved.config.exam_type||'Examination')} · ${String(saved.config.exam_mode||'THEORY')} · ${saved.started_at ? new Date(saved.started_at).toLocaleString() : 'saved run'}`);
    } catch(e) {setError(e instanceof Error?e.message:'Could not open this examination run.');}
    finally {setBusy(false);}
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
        if(job.status==='SUCCESS'&&job.result){setResult(job.result);setSection('ALL');setSession('ALL');setView('Master schedule');void fetchJson<{runs:ExamRun[]}>(`${api}/exam/runs`).then(data=>setRuns(data.runs)).catch(()=>{});return;}
        if(job.status==='FAILURE')throw new Error(job.error||'Planner failed.');
        setProgress(job.status==='PENDING'?'Waiting for an available worker…':'Allocating papers, suitable rooms and independent invigilators…');
        await new Promise(resolve=>setTimeout(resolve,1000));
        job=await fetchJson<Job>(`${api}/exam/jobs/${jobId}`);
      }
      throw new Error('The planner is taking longer than expected. Retry after checking worker status.');
    }catch(e){if(mounted.current){setError(e instanceof Error?e.message:'Generation failed');void fetchJson<{runs:ExamRun[]}>(`${api}/exam/runs`).then(data=>setRuns(data.runs)).catch(()=>{});}}
    finally{if(mounted.current){setBusy(false);setProgress('');}}
  };
  return (
    <div className="space-y-6 font-sans">
      <WorkspaceHeading
        title="Examination planning"
        description="Choose papers and exam rules, then review the schedule, seating and faculty duties together."
      >
        <button
          type="button"
          onClick={() => void load()}
          disabled={busy}
          className="px-3.5 py-1.5 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 text-primary ${busy ? 'animate-spin' : ''}`} />
          <span>Refresh academic data</span>
        </button>
      </WorkspaceHeading>

      {error && (
        <div className="p-3.5 rounded-xl bg-red-500/10 border border-red-500/30 text-xs font-semibold text-red-700 dark:text-red-300 flex items-center gap-2" role="alert">
          <AlertTriangle className="w-4 h-4 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      )}

      <AdvancedDiagnostics title={`Saved examination runs (${runs.length})`}>
        <div className="space-y-2">
          {runs.length===0 ? (
            <p className="text-xs text-muted-foreground">Generated plans will be saved here so you can reopen them later.</p>
          ) : runs.map((run)=>(
            <div key={run.id} className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-xl border border-border bg-muted/20">
              <div className="min-w-0">
                <p className="text-xs font-bold text-foreground">{String(run.config.exam_type||'Examination')} · {String(run.config.exam_mode||'THEORY')} · {run.started_at ? new Date(run.started_at).toLocaleString() : `Run #${run.id}`}</p>
                <p className="text-[11px] text-muted-foreground">{run.status.toUpperCase()} · {Array.isArray(run.config.target_sections) ? run.config.target_sections.length : 0} sections{run.error_message ? ` · ${run.error_message}` : ''}</p>
              </div>
              <button type="button" onClick={()=>void openRun(run.id)} disabled={busy||!run.has_result} className="shrink-0 px-3 py-1.5 rounded-lg border border-border bg-card hover:bg-muted text-xs font-bold text-foreground cursor-pointer disabled:opacity-50">
                Open saved plan
              </button>
            </div>
          ))}
        </div>
      </AdvancedDiagnostics>

      <section className="bg-card border border-border rounded-2xl p-4 sm:p-6 shadow-sm space-y-5" aria-label="Exam setup">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-border">
          <div>
            <h2 className="text-base sm:text-lg font-black text-foreground tracking-tight flex items-center gap-2">
              <Calendar className="w-5 h-5 text-primary" />
              Plan an examination
            </h2>
            <p className="text-xs text-muted-foreground mt-0.5">
              Theory and practical components come from each section’s curriculum.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5 p-3.5 bg-muted/30 rounded-2xl border border-border">
          <EntitySelect
            label="Exam preset"
            value={preset}
            onChange={selectPreset}
            disabled={busy}
            options={[
              { value: 'MID_TERM_1', label: 'Mid-term 1' },
              { value: 'MID_TERM_2', label: 'Mid-term 2' },
              { value: 'END_SEM', label: 'Semester theory' },
              { value: 'LAB', label: 'Practical / lab' },
              { value: 'COMBINED', label: 'Combined theory and practical' },
            ]}
          />
          <EntitySelect
            label="Student cohort"
            value={cohort}
            onChange={setCohort}
            disabled={busy}
            options={[
              { value: 'ALL', label: 'All sections' },
              { value: '1', label: 'Year 1' },
              { value: '2', label: 'Year 2' },
              { value: '3', label: 'Year 3' },
              { value: '4', label: 'Year 4' },
              { value: 'CUSTOM', label: 'Select sections…' },
            ]}
          />
          <div className="flex flex-col gap-1.5 flex-1 min-w-[170px]">
            <label className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">Start date</label>
            <input
              type="date"
              value={start}
              disabled={busy}
              onChange={(e) => setStart(e.target.value)}
              className="bg-card border border-border text-foreground rounded-xl min-h-[38px] px-3 py-1.5 text-xs font-bold shadow-2xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary cursor-pointer disabled:opacity-50"
            />
          </div>
          <EntitySelect
            label="Examination window"
            value={days}
            onChange={setDays}
            disabled={busy}
            options={Array.from({ length: 21 }, (_, i) => ({
              value: String(i + 1),
              label: `${i + 1} ${i ? 'days' : 'day'}`,
            }))}
          />
          <EntitySelect
            label="Papers per section"
            value={papers}
            onChange={setPapers}
            disabled={busy}
            options={[
              { value: '0', label: 'All eligible papers' },
              ...[1, 2, 3].map((n) => ({ value: String(n), label: `${n} ${n === 1 ? 'paper' : 'papers'}` })),
            ]}
          />
        </div>

        <div className="p-3.5 rounded-2xl border border-border bg-card space-y-3" aria-label="Examination session times">
          <div>
            <h3 className="text-xs font-extrabold text-foreground">Examination session times</h3>
            <p className="text-[11px] text-muted-foreground mt-0.5">Times use India Standard Time. Choose quarter-hour times; sessions must be ordered and non-overlapping.</p>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {([
              ['Morning starts',morningStart,setMorningStart],['Morning ends',morningEnd,setMorningEnd],
              ['Afternoon starts',afternoonStart,setAfternoonStart],['Afternoon ends',afternoonEnd,setAfternoonEnd],
            ] as const).map(([label,value,setValue])=>(
              <label key={label} className="flex flex-col gap-1.5 text-[11px] font-extrabold text-muted-foreground">
                {label}
                <input type="time" step={900} value={value} disabled={busy} onChange={event=>setValue(event.target.value)}
                  aria-invalid={!timeWindowValid} aria-describedby="exam-time-help"
                  className="bg-card border border-border text-foreground rounded-xl min-h-[38px] px-3 py-1.5 text-xs font-bold shadow-2xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary disabled:opacity-50" />
              </label>
            ))}
          </div>
          <p id="exam-time-help" className={`text-[11px] ${timeWindowValid?'text-muted-foreground':'text-destructive font-semibold'}`} role={timeWindowValid?undefined:'alert'}>
            {!timeValuesValid ? 'Use valid times on 15-minute increments.' : !timeWindowValid ? 'Order the sessions so morning ends before afternoon starts.' : !practicalDurationValid ? 'Practical duration must fit inside both session windows.' : `Morning ${morningStart}–${morningEnd} · Afternoon ${afternoonStart}–${afternoonEnd} · one paper per section per day · 50% seating capacity`}
          </p>
        </div>

        <AdvancedDiagnostics title="Exam settings">
          <div className="space-y-3">
            {mode !== 'THEORY' && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="flex flex-col gap-1.5">
                  <label className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
                    Maximum students per practical room (0 = automatic)
                  </label>
                  <input
                    type="number"
                    min="0"
                    max="500"
                    value={batchSize}
                    disabled={busy}
                    onChange={(e) => {
                      setBatchSize(e.target.value);
                      setPreflight(null);
                    }}
                    className="bg-card border border-border text-foreground rounded-xl min-h-[38px] px-3 py-1.5 text-xs font-bold shadow-2xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
                  />
                </div>
                <div className="flex flex-col gap-1.5">
                  <label className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
                    Practical duration (minutes)
                  </label>
                  <input
                    type="number"
                    min="1"
                    max="180"
                    value={practicalMinutes}
                    disabled={busy}
                    onChange={(e) => {
                      setPracticalMinutes(e.target.value);
                      setPreflight(null);
                    }}
                    className="bg-card border border-border text-foreground rounded-xl min-h-[38px] px-3 py-1.5 text-xs font-bold shadow-2xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
                  />
                </div>
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="flex flex-col gap-1.5">
                <label className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
                  Excluded dates
                </label>
                <input
                  disabled={busy}
                  value={excludedDates}
                  onChange={(e) => {
                    setExcludedDates(e.target.value);
                    setPreflight(null);
                  }}
                  placeholder="YYYY-MM-DD, YYYY-MM-DD"
                  className="bg-card border border-border text-foreground rounded-xl min-h-[38px] px-3 py-1.5 text-xs font-bold shadow-2xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
                />
              </div>
              <p className="self-end text-xs text-muted-foreground font-semibold">Physical seating is fixed at 50% capacity by examination policy.</p>
            </div>
          </div>
        </AdvancedDiagnostics>

        {cohort === 'CUSTOM' && (
          <div className="p-3.5 rounded-2xl border border-border bg-muted/20 space-y-3">
            <div className="flex flex-col gap-1.5">
              <label className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">Find sections</label>
              <input
                value={sectionQuery}
                onChange={(e) => setSectionQuery(e.target.value)}
                placeholder="Search section name…"
                className="bg-card border border-border text-foreground rounded-xl min-h-[38px] px-3 py-1.5 text-xs font-bold shadow-2xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
              />
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2 max-h-48 overflow-y-auto custom-scrollbar p-2 bg-card rounded-xl border border-border">
              {overview?.sections
                .filter((s) => s.name.toLowerCase().includes(sectionQuery.toLowerCase()))
                .map((s) => (
                  <label key={s.id} className="flex items-center gap-2 text-xs font-medium cursor-pointer p-1 rounded hover:bg-muted">
                    <input
                      type="checkbox"
                      disabled={busy}
                      checked={selected.includes(s.name)}
                      onChange={(e) =>
                        setSelected((prev) =>
                          e.target.checked ? [...prev, s.name] : prev.filter((n) => n !== s.name)
                        )
                      }
                      className="rounded border-border text-primary focus:ring-primary"
                    />
                    <span>{s.name}</span>
                  </label>
                ))}
            </div>
            <span className="text-xs text-muted-foreground font-bold">{selected.length} selected</span>
          </div>
        )}

        <AdvancedDiagnostics title={`Select specific papers (${selectedSubjects.length || 'all eligible'})`}>
          <div className="space-y-3">
            <div className="flex flex-col gap-1.5">
              <label className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">Find course</label>
              <input
                value={paperQuery}
                onChange={(e) => setPaperQuery(e.target.value)}
                placeholder="Search code or title…"
                className="bg-card border border-border text-foreground rounded-xl min-h-[38px] px-3 py-1.5 text-xs font-bold shadow-2xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
              />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2 max-h-48 overflow-y-auto custom-scrollbar p-2 bg-card rounded-xl border border-border">
              {availableSubjects
                .filter((s) => `${s.code} ${s.full_name}`.toLowerCase().includes(paperQuery.toLowerCase()))
                .map((s) => (
                  <label key={s.code} className="flex items-center gap-2 text-xs font-medium cursor-pointer p-1 rounded hover:bg-muted">
                    <input
                      type="checkbox"
                      disabled={busy}
                      checked={selectedSubjects.includes(s.code)}
                      onChange={(e) =>
                        setSelectedSubjects((prev) =>
                          e.target.checked ? [...prev, s.code] : prev.filter((n) => n !== s.code)
                        )
                      }
                      className="rounded border-border text-primary focus:ring-primary"
                    />
                    <span className="truncate">{s.code} — {s.full_name}</span>
                  </label>
                ))}
            </div>
            <button
              type="button"
              onClick={() => setSelectedSubjects([])}
              className="px-3 py-1.5 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all cursor-pointer"
            >
              Use all eligible papers
            </button>
          </div>
        </AdvancedDiagnostics>

        <AdvancedDiagnostics title="Optional student and seat records">
          <div className="space-y-3 text-xs">
            <p className="text-muted-foreground">
              Import a JSON file to check individual clashes and produce student tickets. Enrolments need section, subject, component (THEORY or PRACTICAL), student_id and name. Seats need room and seat. Both accept an optional accessible flag. Practical examiner approvals can be provided in an optional examiners array using faculty_id and subject fields.
            </p>
            <div className="flex flex-col gap-1.5">
              <label className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
                Enrolments and usable seats
              </label>
              <input
                type="file"
                accept=".json,application/json"
                disabled={busy}
                onChange={(e) => void importExamInputs(e.target.files?.[0])}
                className="bg-card border border-border text-foreground rounded-xl p-2 text-xs file:mr-3 file:py-1 file:px-3 file:rounded-lg file:border-0 file:text-xs file:font-bold file:bg-primary file:text-primary-foreground hover:file:bg-primary-hover cursor-pointer"
              />
            </div>
            {inputFilename && (
              <div className="flex items-center justify-between gap-2 p-2 rounded-xl bg-muted/40 border border-border">
                <span className="font-semibold text-foreground">{inputFilename}</span>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setExamInputs(null);
                    setInputFilename('');
                    setPreflight(null);
                  }}
                  className="px-2.5 py-1 rounded-lg border border-border text-xs font-bold hover:bg-muted cursor-pointer"
                >
                  Remove imported records
                </button>
              </div>
            )}
          </div>
        </AdvancedDiagnostics>

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-3 border-t border-border">
          <p className="text-xs text-muted-foreground">
            {targets.length} sections · AM {morningStart}–{morningEnd} / PM {afternoonStart}–{afternoonEnd}. One paper per section each day.
          </p>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busy || !overview || !targets.length || !start || !timeWindowValid || !practicalDurationValid}
              onClick={() => void inspectPapers()}
              className="px-3.5 py-2 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50"
            >
              <SearchCheck className="w-4 h-4 text-primary" />
              <span>Check papers and capacity</span>
            </button>
            <button
              type="button"
              disabled={busy || !overview || !targets.length || !start || !timeWindowValid || !practicalDurationValid}
              onClick={() => void generate()}
              className="px-4 py-2 rounded-xl bg-gradient-to-r from-primary to-indigo-600 hover:from-primary-hover hover:to-indigo-700 text-white text-xs font-extrabold shadow-md shadow-primary/20 transition-all flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              {busy ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
              <span>{busy ? 'Planning…' : 'Generate exam schedule'}</span>
            </button>
          </div>
        </div>

        {busy && (
          <div className="p-3.5 rounded-xl bg-primary/10 border border-primary/20 text-xs font-semibold text-primary flex items-center gap-2" role="status" aria-live="polite">
            <RefreshCw className="w-4 h-4 animate-spin shrink-0" />
            <span>{progress}</span>
          </div>
        )}
      </section>

      {preflight && (
        <section className="bg-card border border-border rounded-2xl p-4 sm:p-6 shadow-sm space-y-4 animate-in fade-in duration-200">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-foreground">Capacity &amp; Paper Preflight</h3>
            <span className="text-xs text-muted-foreground font-semibold">{preflight.available_days} available examination days</span>
          </div>

          {preflight.shortages.map((message) => (
            <div key={message} className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs font-semibold text-amber-800 dark:text-amber-200 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 text-amber-600" />
              <span>{message}</span>
            </div>
          ))}

          {preflight.sections_without_papers.length > 0 && (
            <p className="text-xs text-muted-foreground">
              No matching papers: {preflight.sections_without_papers.join(', ')}
            </p>
          )}

          <StudioResultsTable
            title="Exam paper and capacity check"
            rows={preflight.papers}
            filename="VFSTR_exam_preflight"
            columns={[
              { key: 'section', label: 'Section', value: (r) => r.section },
              { key: 'course', label: 'Paper', value: (r) => r.subject },
              { key: 'component', label: 'Component', value: (r) => r.component },
              { key: 'students', label: 'Students', value: (r) => r.registered_students },
              { key: 'rooms', label: 'Suitable rooms', value: (r) => r.suitable_rooms },
              { key: 'seats', label: 'Suitable seats per session', value: (r) => r.available_seats },
              { key: 'shortfall', label: 'Seat shortfall', value: (r) => r.seat_shortfall },
              { key: 'examiners', label: 'Approved practical examiners', value: (r) => r.approved_examiner_count ?? 'Not provided' },
            ]}
          />
        </section>
      )}

      {result && (
        <section className="bg-card border border-border rounded-2xl p-4 sm:p-6 shadow-sm space-y-5 animate-in fade-in duration-200" aria-label="Exam results">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-border">
            <div>
              <h2 className="text-base sm:text-lg font-black text-foreground tracking-tight">Generated examination plan</h2>
              <p className="text-xs text-muted-foreground mt-0.5">{resultLabel}</p>
            </div>
            {result.status === 'COMPLETED' && (
              <StudioReportPackage
                filename="VFSTR_exam_package"
                reports={[
                  {
                    title: 'Exam schedule',
                    headers: examColumns.map((c) => c.label),
                    rows: result.scheduled_exams.map((e) => examColumns.map((c) => c.value(e))),
                  },
                  {
                    title: 'Room seating',
                    headers: ['Date', 'Session', 'Room', 'Paper', 'Section', 'Students', 'Capacity'],
                    rows: result.scheduled_exams.flatMap((e) =>
                      e.room_allocations.map((r) => [
                        e.date,
                        e.session,
                        r.room,
                        e.subject,
                        e.section,
                        r.students_allocated,
                        r.exam_capacity,
                      ])
                    ),
                  },
                  {
                    title: 'Faculty duties',
                    headers: ['Faculty', 'Role', 'Date', 'Session', 'Room', 'Paper'],
                    rows: result.scheduled_exams.flatMap((e) => [
                      ...e.room_allocations.map((r) => [r.invigilator, 'Invigilator', e.date, e.session, r.room, e.subject]),
                      ...(e.examiner ? [[e.examiner, 'Examiner', e.date, e.session, e.allocated_rooms.join('; '), e.subject]] : []),
                    ]),
                  },
                  {
                    title: 'Validation',
                    headers: ['Requested papers', 'Allocated papers', 'Hard violations'],
                    rows: [[result.requested_papers, result.total_exams_scheduled, result.audit_report.hard_violations]],
                  },
                ]}
              />
            )}
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {[
              { value: result.total_exams_scheduled, label: 'Papers scheduled' },
              { value: result.requested_papers, label: 'Papers requested' },
              { value: result.audit_report.is_valid ? 'Passed' : 'Needs attention', label: 'Independent validation' },
              { value: result.status === 'COMPLETED' ? `${(result.execution_time_ms / 1000).toFixed(1)}s` : '—', label: 'Planning time' },
            ].map((stat) => (
              <div key={stat.label} className="p-3.5 rounded-xl border border-border bg-muted/40 flex flex-col gap-0.5">
                <strong className="text-lg font-black text-foreground">{stat.value}</strong>
                <span className="text-[11px] font-bold text-muted-foreground">{stat.label}</span>
              </div>
            ))}
          </div>

          {result.status !== 'COMPLETED' ? (
            <div className="p-3.5 rounded-xl bg-red-500/10 border border-red-500/30 text-xs font-semibold text-red-700 dark:text-red-300" role="alert">
              {result.diagnostics.join(' ')}
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex items-center gap-1 p-1 bg-muted rounded-xl border border-border overflow-x-auto">
                {(hasTickets ? [...views, 'Student tickets' as const] : views).map((v) => (
                  <button
                    key={v}
                    type="button"
                    aria-pressed={view === v}
                    onClick={() => setView(v)}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
                      view === v
                        ? 'bg-card text-foreground shadow-2xs font-extrabold'
                        : 'text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    {v}
                  </button>
                ))}
              </div>

              {view !== 'Validation' && (
                <div className="flex flex-wrap items-center gap-3 p-3 bg-muted/30 rounded-xl border border-border">
                  {view === 'By section' && (
                    <EntitySelect label="Section" value={section} onChange={setSection} options={sectionOptions} />
                  )}
                  <EntitySelect
                    label="Session"
                    value={session}
                    onChange={setSession}
                    options={[
                      { value: 'ALL', label: 'All sessions' },
                      { value: 'MORNING', label: 'Morning' },
                      { value: 'AFTERNOON', label: 'Afternoon' },
                    ]}
                  />
                </div>
              )}

              {view === 'Master schedule' && (
                <div className="flex items-center gap-1 p-1 bg-muted rounded-xl border border-border w-fit">
                  <button
                    type="button"
                    aria-pressed={presentation === 'TABLE'}
                    onClick={() => setPresentation('TABLE')}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                      presentation === 'TABLE'
                        ? 'bg-card text-foreground shadow-2xs font-extrabold'
                        : 'text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    Table
                  </button>
                  <button
                    type="button"
                    aria-pressed={presentation === 'CALENDAR'}
                    onClick={() => setPresentation('CALENDAR')}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                      presentation === 'CALENDAR'
                        ? 'bg-card text-foreground shadow-2xs font-extrabold'
                        : 'text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    Calendar
                  </button>
                </div>
              )}

              {view === 'Master schedule' && presentation === 'CALENDAR' && (
                <div className="space-y-4">
                  {Array.from(new Set(filtered.map((e) => e.date))).map((date) => (
                    <div key={date} className="p-4 rounded-xl border border-border bg-card space-y-3">
                      <h3 className="text-sm font-bold text-foreground">{date}</h3>
                      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2">
                        {filtered
                          .filter((e) => e.date === date)
                          .map((e) => (
                            <article
                              key={`${e.section}-${e.subject}-${e.component}`}
                              className="p-3 rounded-lg border border-border bg-muted/30 space-y-1 text-xs"
                            >
                              <strong className="block text-foreground">{e.section} · {e.subject}</strong>
                              <p className="text-muted-foreground font-semibold">{e.session} · {e.component}</p>
                              <p className="text-foreground truncate">{e.subject_name}</p>
                              <p className="text-muted-foreground text-[11px]">{e.allocated_rooms.join(', ')}</p>
                            </article>
                          ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {(view === 'By section' || (view === 'Master schedule' && presentation === 'TABLE')) && (
                <StudioResultsTable
                  key={view}
                  title={view}
                  rows={filtered}
                  columns={examColumns}
                  filename="VFSTR_exam_schedule"
                />
              )}

              {view === 'Seating plan' && (
                <StudioResultsTable
                  title="Room seating allocations"
                  rows={seating}
                  filename="VFSTR_exam_seating"
                  columns={[
                    { key: 'date', label: 'Date', value: (r) => r.date },
                    { key: 'session', label: 'Session', value: (r) => r.session, sortValue: (r) => (r.session === 'MORNING' ? 0 : 1) },
                    { key: 'room', label: 'Room', value: (r) => r.room },
                    { key: 'section', label: 'Section', value: (r) => r.section },
                    { key: 'subject', label: 'Paper', value: (r) => r.subject },
                    { key: 'component', label: 'Component', value: (r) => r.component },
                    { key: 'type', label: 'Venue type', value: (r) => r.room_type },
                    { key: 'batch', label: 'Practical batch', value: (r) => r.batch ?? '' },
                    { key: 'students', label: 'Students allocated', value: (r) => r.students_allocated },
                    { key: 'capacity', label: 'Exam capacity', value: (r) => r.exam_capacity },
                    { key: 'inv', label: 'Invigilator', value: (r) => r.invigilator },
                  ]}
                />
              )}

              {view === 'Invigilation' && (
                <StudioResultsTable
                  title="Faculty invigilation duties"
                  rows={duties}
                  filename="VFSTR_exam_invigilation"
                  initialSort="name"
                  columns={[
                    { key: 'name', label: 'Faculty', value: (r) => r.name },
                    { key: 'date', label: 'Date', value: (r) => r.date },
                    { key: 'session', label: 'Session', value: (r) => r.session, sortValue: (r) => (r.session === 'MORNING' ? 0 : 1) },
                    { key: 'room', label: 'Room', value: (r) => r.room },
                    { key: 'section', label: 'Section', value: (r) => r.section },
                    { key: 'paper', label: 'Paper', value: (r) => r.subject },
                  ]}
                />
              )}

              {view === 'Student tickets' && (
                <StudioResultsTable
                  title="Student tickets and seats"
                  rows={tickets}
                  filename="VFSTR_student_tickets"
                  columns={[
                    { key: 'id', label: 'Student ID', value: (r) => r.student_id },
                    { key: 'name', label: 'Student', value: (r) => r.name },
                    { key: 'subject', label: 'Paper', value: (r) => r.subject },
                    { key: 'component', label: 'Component', value: (r) => r.component },
                    { key: 'date', label: 'Date', value: (r) => r.date },
                    { key: 'session', label: 'Session', value: (r) => r.session },
                    { key: 'room', label: 'Room', value: (r) => r.room },
                    { key: 'seat', label: 'Seat', value: (r) => r.seat },
                  ]}
                />
              )}

              {view === 'Validation' && (
                <StudioResultsTable
                  title="Validation report"
                  rows={[
                    { check: 'Independent audit', outcome: result.audit_report.is_valid ? 'Passed' : 'Failed' },
                    { check: 'Paper completeness', outcome: `${result.total_exams_scheduled} / ${result.requested_papers}` },
                    { check: 'Hard violations', outcome: String(result.audit_report.hard_violations) },
                    ...result.audit_report.violations.map((violation, index) => ({ check: `Violation ${index + 1}`, outcome: violation })),
                  ]}
                  columns={[
                    { key: 'check', label: 'Check', value: (r) => r.check },
                    { key: 'outcome', label: 'Outcome', value: (r) => r.outcome },
                  ]}
                  filename="VFSTR_exam_validation"
                />
              )}
            </div>
          )}
        </section>
      )}

      <AdvancedDiagnostics title="Academic data and resource directory">
        <div className="space-y-4">
          <div className="flex items-center gap-1 p-1 bg-muted rounded-xl border border-border mb-3 w-fit">
            {['Sections', 'Courses', 'Exam halls', 'Faculty'].map((v) => (
              <button
                key={v}
                type="button"
                aria-pressed={metadata === v}
                onClick={() => setMetadata(v)}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  metadata === v
                    ? 'bg-card text-foreground shadow-2xs font-extrabold'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                {v}
              </button>
            ))}
          </div>

          {metadata === 'Sections' && (
            <StudioResultsTable
              title="Academic sections"
              rows={overview?.sections || []}
              columns={[
                { key: 'name', label: 'Section', value: (r) => r.name },
                { key: 'year', label: 'Year', value: (r) => r.year_level },
                { key: 'strength', label: 'Students', value: (r) => r.student_count },
              ]}
              filename="VFSTR_sections"
            />
          )}

          {metadata === 'Courses' && (
            <StudioResultsTable
              title="Curriculum courses"
              rows={overview?.subjects || []}
              columns={[
                { key: 'code', label: 'Code', value: (r) => r.code },
                { key: 'title', label: 'Title', value: (r) => r.full_name },
                { key: 'lab', label: 'Has practical component', value: (r) => (r.is_lab ? 'Yes' : 'No') },
              ]}
              filename="VFSTR_courses"
            />
          )}

          {metadata === 'Exam halls' && (
            <StudioResultsTable
              title="Available physical exam halls"
              rows={overview?.exam_halls || []}
              columns={[
                { key: 'code', label: 'Room', value: (r) => r.code },
                { key: 'type', label: 'Type', value: (r) => r.room_type },
                { key: 'capacity', label: 'Physical seats', value: (r) => r.total_capacity },
                { key: 'exam', label: 'Seats at 50%', value: (r) => r.exam_capacity_50 },
              ]}
              filename="VFSTR_exam_halls"
            />
          )}

          {metadata === 'Faculty' && (
            <StudioResultsTable
              title="Faculty directory"
              rows={overview?.invigilator_pool || []}
              columns={[
                { key: 'name', label: 'Name', value: (r) => r.name },
                { key: 'role', label: 'Designation', value: (r) => r.designation },
              ]}
              filename="VFSTR_faculty"
            />
          )}
        </div>
      </AdvancedDiagnostics>
    </div>
  );
}
