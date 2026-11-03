'use client';
import { useState } from 'react';
import { getApiBaseUrl } from '@/lib/api';
import { AdvancedDiagnostics } from './StudioUI';

export function StudioQualifications(){
  const [draft,setDraft]=useState('[]');
  const [loaded,setLoaded]=useState(false);
  const [busy,setBusy]=useState(false);
  const [message,setMessage]=useState('');
  const [error,setError]=useState(false);
  async function request(save=false){
    setBusy(true);setMessage('');setError(false);
    try{
      const token=localStorage.getItem('token');
      const response=await fetch(getApiBaseUrl()+'/api/v1/agent/substitute/qualifications',{
        method:save?'PUT':'GET',
        headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{})},
        ...(save?{body:JSON.stringify({records:JSON.parse(draft)})}:{})
      });
      const data=await response.json() as {records?:unknown[];detail?:string};
      if(!response.ok)throw new Error(data.detail||'Could not load qualifications.');
      setDraft(JSON.stringify(data.records||[],null,2));setLoaded(true);
      if(save)setMessage('Approved qualifications saved. Run a new substitute search to use them.');
    }catch(e){setError(true);setMessage(e instanceof Error?e.message:'Could not update qualifications.');}
    finally{setBusy(false);}
  }
  return <AdvancedDiagnostics title="Coordinator-approved qualifications"><div className="studio-stack">
    <p>Approve a faculty member to cover a course using the faculty ID and exact subject code. These records are checked alongside existing teaching assignments.</p>
    <button className="studio-button" disabled={busy} onClick={()=>void request()}>Load approved qualifications</button>
    {loaded&&<><label className="studio-field">Qualification records (JSON)<textarea rows={7} value={draft} disabled={busy} onChange={e=>setDraft(e.target.value)} placeholder='[{"faculty_id":123,"subject":"COURSE_CODE"}]'/></label>
    <button className="studio-button" disabled={busy} onClick={()=>{if(window.confirm('Replace the approved qualification list with these records?'))void request(true);}}>Save approved qualifications</button></>}
    {message&&<p role={error?'alert':'status'}>{message}</p>}
  </div></AdvancedDiagnostics>;
}
