'use client';

import { useEffect, useState } from 'react';
import { getApiBaseUrl, timetableApi } from '@/lib/api';
import { AdvancedDiagnostics, EntitySelect } from './StudioUI';
import { StudioResultsTable } from './StudioResultsTable';

type Row = Record<string, string | number>;
type Version = { id: number; version_label?: string };
const reports = [
  {value:'coverage',label:'Course backup coverage'},
  {value:'faculty',label:'Faculty workload and free periods'},
  {value:'curriculum',label:'Curriculum fulfilment'},
  {value:'rooms',label:'Room utilisation'},
  {value:'protected',label:'Protected periods'},
  {value:'comparison',label:'Saved version comparison'},
];
export function StudioOperations({versionId}:{versionId?:number}) {
  const [kind,setKind]=useState('coverage');
  const [compare,setCompare]=useState('');
  const [section,setSection]=useState('');
  const [versions,setVersions]=useState<Version[]>([]);
  const [result,setResult]=useState<{title:string; rows:Row[]}|null>(null);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  useEffect(()=>{void timetableApi.getVersions().then(r=>setVersions(r.data)).catch(()=>setVersions([]));},[]);
  useEffect(()=>{setResult(null);},[versionId,kind,compare,section]);
  async function run(){
    if(!versionId)return;
    setBusy(true);setError('');setResult(null);
    try {
      const params=new URLSearchParams({kind,version_id:String(versionId)});
      if(kind!=='faculty'&&section.trim())params.set('scope',section.trim());
      if(kind==='comparison')params.set('compare_id',compare);
      const response=await fetch(getApiBaseUrl()+'/api/v1/agent/reports/operations?'+params);
      const data=await response.json() as {rows?:Row[];detail?:string};
      if(!response.ok)throw new Error(data.detail || 'Could not load report.');
      setResult({title:reports.find(r=>r.value===kind)?.label || 'Report',rows:data.rows || []});
    }catch(e){setError(e instanceof Error?e.message:'Could not load report.');}
    finally{setBusy(false);}
  }
  const columns=Object.keys(result?.rows[0]||{}).map(key=>({key,label:key,value:(row:Row)=>row[key]??''}));
  return <AdvancedDiagnostics title="Operational reports"><div className="studio-stack">
    <div className="studio-toolbar">
      <EntitySelect label="Report" value={kind} onChange={setKind} options={reports} disabled={busy}/>
      {kind!=='faculty'&&<label className="studio-field">Section (optional)<input disabled={busy} value={section} onChange={e=>setSection(e.target.value)} placeholder="All sections"/></label>}
      {kind==='comparison'&&<EntitySelect label="Compare with" value={compare} onChange={setCompare} disabled={busy} options={[{value:'',label:'Choose a version'},...versions.filter(v=>v.id!==versionId).map(v=>({value:String(v.id),label:v.version_label || 'V'+v.id}))]}/>}
      <button className="studio-button studio-button-primary" disabled={busy||!versionId||(kind==='comparison'&&!compare)} onClick={()=>void run()}>{busy?'Loading...':'View report'}</button>
    </div>
    {error&&<p className="studio-error" role="alert">{error}</p>}
    {result&&(result.rows.length?<StudioResultsTable key={result.title} title={result.title} filename="VFSTR_operational_report" rows={result.rows} columns={columns}/>:<p>No records match these selections.</p>)}
  </div></AdvancedDiagnostics>;
}
