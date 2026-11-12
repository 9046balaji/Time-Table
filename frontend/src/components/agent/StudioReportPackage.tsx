'use client';
import { authenticatedFetch } from '@/lib/auth';
import { useState } from 'react';
import { getApiBaseUrl } from '@/lib/api';
import { Package, RefreshCw } from 'lucide-react';

type Report = {title:string;headers:string[];rows:(string|number)[][]};
export function StudioReportPackage({reports,filename}:{reports:Report[];filename:string}){
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  async function download(){
    setBusy(true);setError('');
    try{
      const response=await authenticatedFetch(getApiBaseUrl()+'/api/v1/agent/reports/package',{method:'POST',
        headers:{'Content-Type':'application/json'},body:JSON.stringify({reports})});
      if(!response.ok){const data=await response.json() as {detail?:string};throw new Error(data.detail||'Could not export package.');}
      const url=URL.createObjectURL(await response.blob());
      const link=document.createElement('a');link.href=url;link.download=filename+'.zip';link.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){setError(e instanceof Error?e.message:'Could not export package.');}
    finally{setBusy(false);}
  }
  return (
    <div className="inline-flex flex-col">
      <button
        type="button"
        disabled={busy||!reports.length}
        onClick={()=>void download()}
        className="px-3.5 py-1.5 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50"
      >
        {busy ? <RefreshCw className="w-3.5 h-3.5 animate-spin text-primary" /> : <Package className="w-3.5 h-3.5 text-primary" />}
        <span>{busy ? 'Preparing package...' : 'Download report package'}</span>
      </button>
      {error && <p role="alert" className="text-[11px] text-destructive mt-1 font-semibold">{error}</p>}
    </div>
  );
}
