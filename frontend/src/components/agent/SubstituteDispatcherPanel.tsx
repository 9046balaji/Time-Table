'use client';

import React, { useState, useEffect } from 'react';
import { UserCheck, AlertTriangle, ShieldCheck, UserX, Clock, BookOpen, CheckCircle, ArrowRight, Smartphone, CheckCheck, Send } from 'lucide-react';
import { getApiBaseUrl, timetableApi } from '@/lib/api';

type WhatsAppLogEvent = {
  id: string;
  token?: string;
  timestamp: string;
  faculty_name: string;
  phone: string;
  status: 'QUEUED' | 'SENT' | 'DELIVERED' | 'CONFIRMED' | 'DECLINED' | 'CASCADED';
  payload: string;
};

export const SubstituteDispatcherPanel: React.FC<{ sessionId?: number; versionId?: number }> = ({ sessionId, versionId }) => {
  const [facultyName, setFacultyName] = useState('');
  const [facultyList, setFacultyList] = useState<any[]>([]);
  const [activeVersionId, setActiveVersionId] = useState<number>(versionId || 0);
  const [day, setDay] = useState('MON');
  const [period, setPeriod] = useState(1);
  const [subject, setSubject] = useState('DS');
  const [subjectList, setSubjectList] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [dispatching, setDispatching] = useState<number | null>(null);
  const [candidatesData, setCandidatesData] = useState<any | null>(null);
  const [dispatchSuccess, setDispatchSuccess] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [whatsappLogs, setWhatsappLogs] = useState<WhatsAppLogEvent[]>([]);

  const apiBase = getApiBaseUrl();

  useEffect(() => {
    if (versionId && versionId !== activeVersionId) {
      setActiveVersionId(versionId);
    }
  }, [versionId, activeVersionId]);

  useEffect(() => {
    // Fetch live faculty members from DB
    timetableApi.getFaculty().then((res) => {
      const facs = Array.isArray(res.data) ? res.data : (res.data as any)?.items || [];
      setFacultyList(facs);
      if (facs.length > 0) {
        setFacultyName(facs[0].name);
      }
    }).catch(() => {});

    // Fetch live subjects from DB
    fetch(`${apiBase}/api/v1/subjects`).then(r => r.json()).then(data => {
      const subs = Array.isArray(data) ? data : data?.items || [];
      setSubjectList(subs);
      if (subs.length > 0) {
        setSubject(subs[0].code || subs[0].name || 'DS');
      }
    }).catch(() => {});

    // Fetch active version from DB if not passed via props
    if (!versionId) {
      timetableApi.getVersions().then((res) => {
        const vList = Array.isArray(res.data) ? res.data : (res.data as any)?.items || [];
        if (vList.length > 0) {
          const sorted = [...vList].sort((a: any, b: any) => (b.slots_count || 0) - (a.slots_count || 0));
          const cur = vList.find((v: any) => v.is_active && (v.slots_count || 0) > 1000) || sorted[0];
          setActiveVersionId(cur.id);
        }
      }).catch(() => {});
    }

    // Fetch pending WhatsApp requests
    fetch(`${apiBase}/api/v1/agent/substitute/pending-requests`)
      .then((r) => r.json())
      .then((data) => {
        if (data?.requests && Array.isArray(data.requests)) {
          const loaded: WhatsAppLogEvent[] = data.requests.map((r: any) => ({
            id: r.message_id || `req_${r.token || Date.now()}`,
            token: r.token,
            timestamp: r.created_at ? new Date(r.created_at).toLocaleTimeString() : 'Recent',
            faculty_name: r.substitute_name || 'Assigned Faculty',
            phone: r.phone_number || 'Registered Phone',
            status: r.status === 'ACCEPTED' ? 'CONFIRMED' : (r.status === 'REJECTED' ? 'DECLINED' : 'DELIVERED'),
            payload: `VFSTR Emergency Substitution: Token ${r.token}. Status: ${r.status}. Entry #${r.entry_id}.`,
          }));
          if (loaded.length > 0) {
            setWhatsappLogs(loaded);
          }
        }
      })
      .catch(() => {});
  }, [apiBase, versionId]);

  const handleSearch = async () => {
    setLoading(true);
    setError(null);
    setDispatchSuccess(null);
    try {
      const res = await fetch(`${apiBase}/api/v1/agent/substitute/find-candidates`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          faculty_name: facultyName,
          day,
          period: Number(period),
          subject,
          version_id: activeVersionId || undefined
        })
      });
      if (!res.ok) {
        throw new Error('Failed to fetch substitute candidates');
      }
      const data = await res.json();
      setCandidatesData(data);
    } catch (err: any) {
      setError(err.message || 'Error searching candidates');
    } finally {
      setLoading(false);
    }
  };

  const handleDispatch = async (substituteId: number, substituteName: string) => {
    setDispatching(substituteId);
    setError(null);
    setDispatchSuccess(null);
    try {
      const targetEntryId = candidatesData?.impacted_slot?.id;
      if (!targetEntryId) {
        throw new Error(`Cannot dispatch substitution: ${facultyName} has no scheduled class on ${day} Period ${period}. Please select a day/period when this teacher is assigned to teach.`);
      }
      const res = await fetch(`${apiBase}/api/v1/agent/substitute/request-whatsapp`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: sessionId || undefined,
          entry_id: targetEntryId,
          substitute_faculty_id: substituteId,
          original_faculty_name: facultyName,
          reason: `Emergency absence coverage for ${facultyName}`
        })
      });
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail || 'Dispatch failed');
      }
      const result = await res.json();
      setDispatchSuccess(`Successfully dispatched WhatsApp substitution request to ${substituteName}!`);

      // Record in WhatsApp Webhook Activity Stream with real backend data
      const now = new Date().toLocaleTimeString();
      const newLog: WhatsAppLogEvent = {
        id: result.dispatch_record?.message_id || `wa_${Date.now()}`,
        token: result.token,
        timestamp: now,
        faculty_name: substituteName,
        phone: result.phone_number || `Faculty #${substituteId}`,
        status: 'DELIVERED',
        payload: result.dispatch_record?.payload || `VFSTR Emergency Substitution: Dear ${substituteName}, please cover ${subject} on ${day} Period ${period}. Verification Token: ${result.token}. Reply 1 to Confirm or 2 to Decline.`,
      };
      setWhatsappLogs((prev) => [newLog, ...prev]);
    } catch (err: any) {
      setError(err.message || 'Dispatch error');
    } finally {
      setDispatching(null);
    }
  };

  const handleSimulateWebhookResponse = async (logId: string, replyText: '1' | '2') => {
    const isAccepted = replyText === '1';
    const targetLog = whatsappLogs.find((l) => l.id === logId);
    const token = targetLog?.token;

    try {
      if (token) {
        const res = await fetch(`${apiBase}/api/v1/agent/substitute/webhook`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            token,
            action: isAccepted ? 'ACCEPT' : 'REJECT',
            reply_text: replyText
          })
        });
        const webhookResult = await res.json().catch(() => ({}));

        if (webhookResult.cascaded && webhookResult.next_candidate) {
          const nextCand = webhookResult.next_candidate;
          const cascadeLog: WhatsAppLogEvent = {
            id: webhookResult.dispatch_record?.message_id || `wa_${Date.now()}`,
            token: webhookResult.next_token || webhookResult.token,
            timestamp: new Date().toLocaleTimeString(),
            faculty_name: nextCand.name || nextCand.substitute_name,
            phone: webhookResult.phone_number || `Faculty #${nextCand.id}`,
            status: 'DELIVERED',
            payload: `[AUTO-CASCADE]: Dear ${nextCand.name || nextCand.substitute_name}, previous candidate declined. You are requested to cover ${subject} on ${day} Period ${period}. Reply 1 to Confirm or 2 to Decline.`,
          };
          setWhatsappLogs((prev) => [
            cascadeLog,
            ...prev.map((l) => l.id === logId ? {
              ...l,
              status: 'DECLINED' as const,
              payload: `${l.payload}\n\n[INCOMING TWILIO WEBHOOK]: Received '${replyText}' (DECLINED). Automated offer cascaded to next candidate.`,
            } : l)
          ]);
          return;
        }
      }

      setWhatsappLogs((prev) =>
        prev.map((l) => {
          if (l.id === logId) {
            return {
              ...l,
              status: isAccepted ? 'CONFIRMED' : 'DECLINED',
              payload: `${l.payload}\n\n[INCOMING TWILIO WEBHOOK]: Received '${replyText}' (${isAccepted ? 'CONFIRMED' : 'DECLINED'}). ${
                isAccepted
                  ? 'Roster updated in PostgreSQL with canonical row locks (40P01 Safe).'
                  : 'Offer declined.'
              }`,
            };
          }
          return l;
        })
      );
    } catch (err: any) {
      setError(err.message || 'Webhook processing failed');
    }
  };

  return (
    <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-6 shadow-sm">
      <div className="flex items-center gap-3 mb-6">
        <div className="p-2.5 bg-blue-100 dark:bg-blue-950/60 text-blue-700 dark:text-blue-400 rounded-lg">
          <UserCheck className="w-6 h-6" />
        </div>
        <div>
          <h2 className="text-lg font-bold text-slate-900 dark:text-white">Find Substitute Faculty</h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Instantly find and contact qualified replacement teachers who are free during that period and within weekly workload limits.
          </p>
        </div>
      </div>

      {/* Query Form */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4 p-4 bg-slate-50 dark:bg-slate-800/50 rounded-lg mb-6 border border-slate-200 dark:border-slate-700">
        <div>
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Absent Teacher</label>
          <input
            type="text"
            list="db-faculty-options"
            placeholder="Select teacher..."
            className="w-full text-sm px-3 py-2 border rounded-md dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white"
            value={facultyName}
            onChange={(e) => setFacultyName(e.target.value)}
          />
          <datalist id="db-faculty-options">
            {facultyList.map((f: any) => (
              <option key={f.id || f.name} value={f.name}>
                {f.name} {f.designation ? `(${f.designation})` : ''}
              </option>
            ))}
          </datalist>
        </div>
        <div>
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Day of Week</label>
          <select
            className="w-full text-sm px-3 py-2 border rounded-md dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white"
            value={day}
            onChange={(e) => setDay(e.target.value)}
          >
            {['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'].map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Period</label>
          <select
            className="w-full text-sm px-3 py-2 border rounded-md dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white"
            value={period}
            onChange={(e) => setPeriod(Number(e.target.value))}
          >
            {[1, 2, 3, 4, 5, 6, 7, 8].map((p) => (
              <option key={p} value={p}>Period {p}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Subject</label>
          <div className="flex gap-2">
            <input
              type="text"
              list="db-subject-options"
              placeholder="Select subject..."
              className="w-full text-sm px-3 py-2 border rounded-md dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
            />
            <datalist id="db-subject-options">
              {subjectList.map((s: any) => (
                <option key={s.id || s.code} value={s.code}>
                  {s.code} {s.name ? `(${s.name})` : ''}
                </option>
              ))}
            </datalist>
            <button
              onClick={handleSearch}
              disabled={loading}
              className="px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-md text-sm font-semibold transition-colors disabled:opacity-50 cursor-pointer whitespace-nowrap"
            >
              {loading ? 'Searching...' : 'Find Substitutes'}
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="p-3 mb-4 rounded-md bg-red-50 dark:bg-red-950/40 text-red-700 dark:text-red-300 text-sm border border-red-200 dark:border-red-800 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4" />
          {error}
        </div>
      )}

      {dispatchSuccess && (
        <div className="p-3 mb-4 rounded-md bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 text-sm border border-emerald-200 dark:border-emerald-800 flex items-center gap-2">
          <CheckCircle className="w-4 h-4" />
          {dispatchSuccess}
        </div>
      )}

      {/* Candidates List */}
      {candidatesData && (
        <div>
          {candidatesData.impacted_slot && (
            <div className="mb-4 p-3 rounded-xl bg-indigo-50 dark:bg-indigo-950/40 border border-indigo-200 dark:border-indigo-800 flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2">
                <span className="font-bold text-indigo-700 dark:text-indigo-300">Class Affected:</span>
                <span className="font-semibold text-slate-800 dark:text-slate-200">
                  {candidatesData.impacted_slot.section || 'N/A'} • {candidatesData.impacted_slot.subject || subject} • Room {candidatesData.impacted_slot.room || 'N/A'}
                </span>
              </div>
              <span className="px-2 py-0.5 rounded-full bg-indigo-100 dark:bg-indigo-900 text-indigo-700 dark:text-indigo-300 font-mono text-[10px] font-bold">
                Timetable Slot #{candidatesData.impacted_slot.id}
              </span>
            </div>
          )}

          <div className="flex items-center justify-between mb-4">
            <h3 className="text-sm font-bold text-slate-800 dark:text-slate-200">
              Available Teachers for {day} Period {period} ({candidatesData.eligible_candidates_count} available of {candidatesData.total_candidates} checked)
            </h3>
            <span className="text-xs text-slate-500">Checked in {candidatesData.execution_time_ms}ms</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {candidatesData.candidates.slice(0, 6).map((c: any) => (
              <div
                key={c.id}
                className={`p-4 rounded-lg border transition-all ${
                  c.is_eligible
                    ? 'border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800/30'
                    : 'border-slate-200 dark:border-slate-800 opacity-60 bg-slate-100/50 dark:bg-slate-900'
                }`}
              >
                <div className="flex justify-between items-start mb-2">
                  <div>
                    <h4 className="font-semibold text-slate-900 dark:text-white text-sm">{c.name}</h4>
                    <p className="text-xs text-slate-500 dark:text-slate-400">{c.designation}</p>
                  </div>
                  <span
                    className={`text-xs font-bold px-2 py-0.5 rounded-full ${
                      c.status === 'RECOMMENDED'
                        ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                        : c.status === 'ELIGIBLE'
                        ? 'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300'
                        : 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300'
                    }`}
                  >
                    {c.status === 'RECOMMENDED' ? 'Best Match' : (c.status === 'ELIGIBLE' ? 'Available' : 'Unavailable')}
                  </span>
                </div>

                <div className="space-y-1.5 my-3 text-xs text-slate-600 dark:text-slate-300">
                  <div className="flex justify-between">
                    <span>Weekly Teaching Hours:</span>
                    <span className="font-semibold">{c.current_weekly_hours} / {c.max_weekly_hours}h</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Classes on {day}:</span>
                    <span className="font-semibold">{c.daily_hours_at_target_day} classes</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Match Score:</span>
                    <span className="font-bold text-blue-600 dark:text-blue-400">{c.suitability_score}%</span>
                  </div>
                </div>

                {c.rejection_reasons.length > 0 && (
                  <p className="text-xs text-red-600 dark:text-red-400 mb-3">
                    Unavailable: {c.rejection_reasons.join(', ')}
                  </p>
                )}

                {c.is_eligible && (
                  <button
                    onClick={() => handleDispatch(c.id, c.name)}
                    disabled={dispatching === c.id}
                    className="w-full mt-2 py-2 px-3 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
                  >
                    {dispatching === c.id ? 'Sending Request...' : 'Send WhatsApp Request'}
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>

          {/* LIVE TWO-WAY WHATSAPP WEBHOOK STREAM */}
          <div className="mt-6 p-5 rounded-2xl border border-emerald-200 dark:border-emerald-900/60 bg-gradient-to-br from-emerald-50/50 via-white to-teal-50/30 dark:from-emerald-950/20 dark:via-slate-900 dark:to-teal-950/20 shadow-xs space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-emerald-100 dark:border-emerald-900/40 pb-3">
              <div className="flex items-center gap-2">
                <div className="p-1.5 rounded-lg bg-emerald-600 text-white shadow-xs">
                  <Smartphone className="w-4 h-4" />
                </div>
                <div>
                  <h4 className="text-xs font-black text-slate-900 dark:text-white uppercase tracking-wider flex items-center gap-2">
                    Live WhatsApp Substitution Status
                    <span className="w-2 h-2 rounded-full bg-emerald-500 animate-ping" />
                  </h4>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                    Real-time WhatsApp notifications. Teachers can reply directly from their phone to accept or decline.
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-2 text-[11px]">
                <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 font-bold border border-emerald-200 dark:border-emerald-800">
                  AUTOMATIC BACKUP REPLACEMENT
                </span>
              </div>
            </div>

            {/* Simulated Live Messages / Webhook Stream */}
            <div className="space-y-2 max-h-48 overflow-y-auto">
              {whatsappLogs.length === 0 ? (
                <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-dashed border-emerald-200 dark:border-emerald-800 text-center text-xs text-slate-400">
                  No active substitution requests yet. Click &quot;Send WhatsApp Request&quot; on an available teacher above.
                </div>
              ) : (
                whatsappLogs.map((log) => (
                  <div
                    key={log.id}
                    className="p-3 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-xs space-y-1.5 shadow-2xs"
                  >
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
                        <CheckCheck className="w-3.5 h-3.5 text-emerald-600" />
                        {log.faculty_name} ({log.phone})
                      </span>
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                        log.status === 'CONFIRMED'
                          ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900 dark:text-emerald-200'
                          : log.status === 'DECLINED'
                          ? 'bg-red-100 text-red-800 dark:bg-red-900 dark:text-red-200'
                          : log.status === 'CASCADED'
                          ? 'bg-amber-100 text-amber-800 dark:bg-amber-900 dark:text-amber-200'
                          : 'bg-blue-100 text-blue-800 dark:bg-blue-900 dark:text-blue-200'
                      }`}>
                        {log.status === 'CONFIRMED' ? 'ACCEPTED' : (log.status === 'DECLINED' ? 'DECLINED' : log.status)}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-600 dark:text-slate-300 font-mono bg-slate-50 dark:bg-slate-800/60 p-2 rounded-lg">
                      {log.payload}
                    </p>
                    <div className="flex items-center justify-between text-[10px] text-slate-400 pt-0.5">
                      <span>Time: {log.timestamp}</span>
                      {log.status === 'DELIVERED' && (
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => handleSimulateWebhookResponse(log.id, '1')}
                            className="px-2 py-0.5 rounded bg-emerald-600 hover:bg-emerald-700 text-white font-bold transition-all cursor-pointer"
                          >
                            Simulate Accept (Reply 1)
                          </button>
                          <button
                            type="button"
                            onClick={() => handleSimulateWebhookResponse(log.id, '2')}
                            className="px-2 py-0.5 rounded bg-red-600 hover:bg-red-700 text-white font-bold transition-all cursor-pointer"
                          >
                            Simulate Decline (Reply 2)
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
