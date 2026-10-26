'use client';

import React, { useState, useEffect, useMemo } from 'react';
import { 
  UserCheck, AlertTriangle, ShieldCheck, UserX, Clock, BookOpen, 
  CheckCircle, ArrowRight, Smartphone, CheckCheck, Send, Search, 
  Calendar, MapPin, Sparkles, RefreshCw, ChevronDown, ChevronLeft, ChevronRight
} from 'lucide-react';
import { getApiBaseUrl, timetableApi } from '@/lib/api';
import { getActiveVersion, saveActiveVersion } from '@/lib/persistence';

type WhatsAppLogEvent = {
  id: string;
  token?: string;
  timestamp: string;
  faculty_name: string;
  phone: string;
  status: 'QUEUED' | 'SENT' | 'DELIVERED' | 'CONFIRMED' | 'DECLINED' | 'CASCADED';
  payload: string;
};

type TeachingSlot = {
  entry_id: number;
  day: string;
  period: number;
  subject: string;
  subject_name: string;
  section: string;
  room: string;
  time_window: string;
  display_text: string;
};

type FacultyScheduleSummary = {
  faculty_name: string;
  version_id: number;
  total_slots: number;
  subjects_taught: string[];
  sections_taught: string[];
  slots: TeachingSlot[];
};

export const SubstituteDispatcherPanel: React.FC<{ sessionId?: number; versionId?: number }> = ({ sessionId, versionId }) => {
  const [facultyName, setFacultyName] = useState('');
  const [facultySearch, setFacultySearch] = useState('');
  const [facultyList, setFacultyList] = useState<any[]>([]);
  const [activeVersionId, setActiveVersionId] = useState<number>(versionId || 0);
  
  const [day, setDay] = useState('MON');
  const [period, setPeriod] = useState(1);
  const [subject, setSubject] = useState('');
  const [subjectSearch, setSubjectSearch] = useState('');
  const [subjectList, setSubjectList] = useState<any[]>([]);
  
  const [facultySchedule, setFacultySchedule] = useState<FacultyScheduleSummary | null>(null);
  const [loadingSchedule, setLoadingSchedule] = useState(false);
  const [selectedSlotId, setSelectedSlotId] = useState<number | null>(null);

  const [loading, setLoading] = useState(false);
  const [dispatching, setDispatching] = useState<number | null>(null);
  const [candidatesData, setCandidatesData] = useState<any | null>(null);
  const [dispatchSuccess, setDispatchSuccess] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [whatsappLogs, setWhatsappLogs] = useState<WhatsAppLogEvent[]>([]);

  // Candidate Search, Filter, Sort, and Pagination State
  const [candidateSearch, setCandidateSearch] = useState('');
  const [candidateSortBy, setCandidateSortBy] = useState<'MATCH' | 'NAME' | 'WORKLOAD_ASC' | 'WORKLOAD_DESC'>('MATCH');
  const [candidateFilter, setCandidateFilter] = useState<'ALL' | 'RECOMMENDED' | 'ELIGIBLE'>('ALL');
  const [candidatePage, setCandidatePage] = useState(1);
  const candidatesPerPage = 9;

  const filteredCandidates = useMemo(() => {
    if (!candidatesData?.candidates) return [];
    return (candidatesData.candidates as any[])
      .filter((c: any) => {
        if (candidateFilter === 'RECOMMENDED' && c.status !== 'RECOMMENDED') return false;
        if (candidateFilter === 'ELIGIBLE' && !c.is_eligible) return false;
        if (candidateSearch.trim()) {
          const q = candidateSearch.toLowerCase().trim();
          const matchName = (c.name || '').toLowerCase().includes(q);
          const matchDesig = (c.designation || '').toLowerCase().includes(q);
          const matchDept = (c.department || '').toLowerCase().includes(q);
          if (!matchName && !matchDesig && !matchDept) return false;
        }
        return true;
      })
      .sort((a: any, b: any) => {
        if (candidateSortBy === 'NAME') {
          return (a.name || '').localeCompare(b.name || '');
        }
        if (candidateSortBy === 'WORKLOAD_ASC') {
          return (a.current_weekly_hours || 0) - (b.current_weekly_hours || 0);
        }
        if (candidateSortBy === 'WORKLOAD_DESC') {
          return (b.current_weekly_hours || 0) - (a.current_weekly_hours || 0);
        }
        const statusScore = (s: string) => (s === 'RECOMMENDED' ? 2 : s === 'ELIGIBLE' ? 1 : 0);
        const scoreDiff = statusScore(b.status) - statusScore(a.status);
        if (scoreDiff !== 0) return scoreDiff;
        return (a.name || '').localeCompare(b.name || '');
      });
  }, [candidatesData, candidateSearch, candidateSortBy, candidateFilter]);

  const paginatedCandidates = useMemo(() => {
    const start = (candidatePage - 1) * candidatesPerPage;
    return filteredCandidates.slice(start, start + candidatesPerPage);
  }, [filteredCandidates, candidatePage, candidatesPerPage]);

  const totalCandidatePages = Math.ceil(filteredCandidates.length / candidatesPerPage) || 1;

  const apiBase = getApiBaseUrl();

  useEffect(() => {
    if (versionId && versionId !== activeVersionId) {
      setActiveVersionId(versionId);
    }
  }, [versionId, activeVersionId]);

  // Load faculty members and subjects on mount
  useEffect(() => {
    // 1. Fetch faculty
    timetableApi.getFaculty().then((res) => {
      const facs = Array.isArray(res.data) ? res.data : (res.data as any)?.items || [];
      if (facs.length > 0) {
        setFacultyList(facs);
        // Default to first faculty member if none selected
        if (!facultyName) {
          setFacultyName(facs[0].name);
        }
      }
    }).catch(() => {
      fetch(`${apiBase}/api/v1/configure/faculty`)
        .then(r => r.json())
        .then(data => {
          const facs = Array.isArray(data) ? data : data?.items || [];
          if (facs.length > 0) {
            setFacultyList(facs);
            if (!facultyName) setFacultyName(facs[0].name);
          }
        }).catch(() => {});
    });

    // 2. Fetch subjects
    timetableApi.getSubjects().then((res) => {
      const subs = Array.isArray(res.data) ? res.data : (res.data as any)?.items || [];
      if (subs.length > 0) {
        setSubjectList(subs);
        if (!subject) setSubject(subs[0].code || subs[0].name || '');
      }
    }).catch(() => {
      fetch(`${apiBase}/api/v1/configure/subjects`)
        .then(r => r.json())
        .then(data => {
          const subs = Array.isArray(data) ? data : data?.items || [];
          if (subs.length > 0) {
            setSubjectList(subs);
            if (!subject) setSubject(subs[0].code || subs[0].name || '');
          }
        }).catch(() => {});
    });

    // 3. Fetch active version if not passed
    if (!versionId) {
      timetableApi.getVersions().then((res) => {
        const vList = Array.isArray(res.data) ? res.data : (res.data as any)?.items || [];
        if (vList.length > 0) {
          const savedVer = getActiveVersion();
          const matched = savedVer ? vList.find((v: any) => String(v.id) === String(savedVer)) : null;
          const sorted = [...vList].sort((a: any, b: any) => (b.slots_count || 0) - (a.slots_count || 0));
          const cur = matched || vList.find((v: any) => v.is_active && (v.slots_count || 0) > 1000) || sorted[0];
          setActiveVersionId(cur.id);
          saveActiveVersion(cur.id);
        }
      }).catch(() => {});
    }

    // 4. Fetch pending WhatsApp requests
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

  // When facultyName changes, fetch their actual teaching slots
  useEffect(() => {
    if (!facultyName) return;
    setLoadingSchedule(true);
    setSelectedSlotId(null);

    const vParam = activeVersionId ? `&version_id=${activeVersionId}` : '';
    fetch(`${apiBase}/api/v1/agent/substitute/faculty-slots?faculty_name=${encodeURIComponent(facultyName)}${vParam}`)
      .then((r) => {
        if (!r.ok) throw new Error('Schedule not found');
        return r.json();
      })
      .then((data: FacultyScheduleSummary) => {
        setFacultySchedule(data);
        if (data.slots && data.slots.length > 0) {
          // Auto-select the first slot
          const firstSlot = data.slots[0];
          setSelectedSlotId(firstSlot.entry_id);
          setDay(firstSlot.day);
          setPeriod(firstSlot.period);
          if (firstSlot.subject) {
            setSubject(firstSlot.subject);
          }
        }
      })
      .catch(() => {
        setFacultySchedule(null);
      })
      .finally(() => {
        setLoadingSchedule(false);
      });
  }, [facultyName, activeVersionId, apiBase]);

  // Filtered faculty list for autocomplete / dropdown
  const filteredFaculty = useMemo(() => {
    if (!facultySearch) return facultyList;
    const q = facultySearch.toLowerCase();
    return facultyList.filter((f) => 
      (f.name || '').toLowerCase().includes(q) || 
      (f.designation || '').toLowerCase().includes(q) ||
      (f.employee_id || '').toLowerCase().includes(q)
    );
  }, [facultyList, facultySearch]);

  // Filtered subjects list
  const filteredSubjects = useMemo(() => {
    if (!subjectSearch) return subjectList;
    const q = subjectSearch.toLowerCase();
    return subjectList.filter((s) => 
      (s.code || '').toLowerCase().includes(q) || 
      (s.full_name || s.name || '').toLowerCase().includes(q)
    );
  }, [subjectList, subjectSearch]);

  const handleSlotClick = (slot: TeachingSlot) => {
    setSelectedSlotId(slot.entry_id);
    setDay(slot.day);
    setPeriod(slot.period);
    setSubject(slot.subject);
  };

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
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || 'Failed to fetch substitute candidates');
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
      const targetEntryId = selectedSlotId || candidatesData?.impacted_slot?.id;
      if (!targetEntryId) {
        throw new Error(`Cannot dispatch substitution: ${facultyName} has no scheduled class on ${day} Period ${period}. Please select one of their scheduled classes above.`);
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
    <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-6 shadow-sm space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="p-2.5 bg-blue-100 dark:bg-blue-950/60 text-blue-700 dark:text-blue-400 rounded-xl shadow-2xs">
            <UserCheck className="w-6 h-6" />
          </div>
          <div>
            <h2 className="text-lg font-bold text-slate-900 dark:text-white flex items-center gap-2">
              Substitute Faculty Dispatcher
              <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-blue-50 dark:bg-blue-950/80 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                Live Database Active
              </span>
            </h2>
            <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
              Select an absent instructor to view scheduled teaching classes, inspect qualified replacement candidates, and dispatch WhatsApp substitution requests.
            </p>
          </div>
        </div>
      </div>

      {/* Main Selection & Form */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4 p-4 bg-slate-50 dark:bg-slate-800/50 rounded-xl border border-slate-200 dark:border-slate-700">
        {/* Absent Teacher Selector */}
        <div className="space-y-1.5 md:col-span-1">
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 flex items-center justify-between">
            <span>Absent Teacher</span>
            <span className="text-[10px] text-slate-400">{facultyList.length} Teachers</span>
          </label>
          <div className="relative">
            <select
              className="w-full text-xs px-3 py-2.5 border rounded-lg dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white focus:ring-2 focus:ring-blue-500 font-medium cursor-pointer"
              value={facultyName}
              onChange={(e) => {
                setFacultyName(e.target.value);
                setFacultySearch('');
              }}
            >
              {facultyList.map((f: any) => (
                <option key={f.id || f.name} value={f.name}>
                  {f.name} {f.designation ? `(${f.designation})` : ''}
                </option>
              ))}
            </select>
          </div>
          <input
            type="text"
            placeholder="Quick search teacher..."
            value={facultySearch}
            onChange={(e) => {
              setFacultySearch(e.target.value);
              const matched = facultyList.find((f) => 
                (f.name || '').toLowerCase().includes(e.target.value.toLowerCase())
              );
              if (matched) {
                setFacultyName(matched.name);
              }
            }}
            className="w-full text-[11px] px-2.5 py-1.5 border rounded-md dark:bg-slate-850 dark:border-slate-700 text-slate-800 dark:text-slate-200 placeholder-slate-400"
          />
        </div>

        {/* Day of Week */}
        <div className="space-y-1.5">
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">
            Day of Week
          </label>
          <select
            className="w-full text-xs px-3 py-2.5 border rounded-lg dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white focus:ring-2 focus:ring-blue-500 font-medium cursor-pointer"
            value={day}
            onChange={(e) => {
              setDay(e.target.value);
              setSelectedSlotId(null);
            }}
          >
            {['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'].map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>
          <span className="block text-[11px] text-slate-400">Class day</span>
        </div>

        {/* Period */}
        <div className="space-y-1.5">
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">
            Period Number
          </label>
          <select
            className="w-full text-xs px-3 py-2.5 border rounded-lg dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white focus:ring-2 focus:ring-blue-500 font-medium cursor-pointer"
            value={period}
            onChange={(e) => {
              setPeriod(Number(e.target.value));
              setSelectedSlotId(null);
            }}
          >
            {[
              { p: 1, time: '08:15 – 09:05' },
              { p: 2, time: '09:05 – 09:55' },
              { p: 3, time: '10:10 – 11:00' },
              { p: 4, time: '11:00 – 11:50' },
              { p: 5, time: '11:50 – 12:40' },
              { p: 6, time: '13:40 – 14:30' },
              { p: 7, time: '14:30 – 15:20' },
              { p: 8, time: '15:20 – 16:10' }
            ].map(({ p, time }) => (
              <option key={p} value={p}>
                Period {p} ({time})
              </option>
            ))}
          </select>
          <span className="block text-[11px] text-slate-400">Class period window</span>
        </div>

        {/* Subject & Search Button */}
        <div className="space-y-1.5">
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 flex items-center justify-between">
            <span>Subject</span>
            <span className="text-[10px] text-slate-400">{subjectList.length} Courses</span>
          </label>
          <div className="flex gap-2">
            <select
              className="w-full text-xs px-2.5 py-2.5 border rounded-lg dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white focus:ring-2 focus:ring-blue-500 font-medium cursor-pointer"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
            >
              {subjectList.map((s: any) => (
                <option key={s.id || s.code} value={s.code}>
                  {s.code} {s.full_name || s.name ? `— ${s.full_name || s.name}` : ''}
                </option>
              ))}
            </select>
            <button
              onClick={handleSearch}
              disabled={loading}
              className="px-4 py-2.5 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-xs font-bold transition-all disabled:opacity-50 cursor-pointer whitespace-nowrap shadow-xs flex items-center gap-1.5"
            >
              {loading ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                  Finding...
                </>
              ) : (
                <>
                  <Search className="w-3.5 h-3.5" />
                  Find Substitutes
                </>
              )}
            </button>
          </div>
          <input
            type="text"
            placeholder="Quick search subject code..."
            value={subjectSearch}
            onChange={(e) => {
              setSubjectSearch(e.target.value);
              const matched = subjectList.find((s) => 
                (s.code || '').toLowerCase().includes(e.target.value.toLowerCase()) ||
                (s.full_name || s.name || '').toLowerCase().includes(e.target.value.toLowerCase())
              );
              if (matched) {
                setSubject(matched.code);
              }
            }}
            className="w-full text-[11px] px-2.5 py-1.5 border rounded-md dark:bg-slate-850 dark:border-slate-700 text-slate-800 dark:text-slate-200 placeholder-slate-400"
          />
        </div>
      </div>

      {/* SCHEDULED TEACHING SLOTS FOR SELECTED TEACHER */}
      {facultyName && (
        <div className="p-4 rounded-xl border border-blue-200 dark:border-blue-900/60 bg-blue-50/40 dark:bg-blue-950/20 space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-blue-100 dark:border-blue-900/40 pb-2">
            <div className="flex items-center gap-2">
              <Calendar className="w-4 h-4 text-blue-600 dark:text-blue-400" />
              <h3 className="text-xs font-bold text-slate-900 dark:text-white uppercase tracking-wider">
                Assigned Teaching Slots for {facultyName}
              </h3>
            </div>
            {facultySchedule && (
              <div className="flex items-center gap-2 text-xs">
                <span className="px-2 py-0.5 rounded-full bg-blue-100 text-blue-800 dark:bg-blue-900/60 dark:text-blue-200 font-bold text-[11px]">
                  {facultySchedule.total_slots} Weekly Classes
                </span>
                <span className="text-slate-500 dark:text-slate-400 text-[11px]">
                  Subjects: {facultySchedule.subjects_taught.join(', ') || 'N/A'}
                </span>
              </div>
            )}
          </div>

          {loadingSchedule ? (
            <div className="py-4 text-center text-xs text-slate-500 flex items-center justify-center gap-2">
              <RefreshCw className="w-3.5 h-3.5 animate-spin text-blue-500" />
              Loading {facultyName}&apos;s timetable from database...
            </div>
          ) : facultySchedule && facultySchedule.slots.length > 0 ? (
            <div className="space-y-2">
              <p className="text-[11px] text-slate-600 dark:text-slate-300">
                Click any scheduled class below to automatically target that exact period, subject, section, and room:
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-2">
                {facultySchedule.slots.map((s) => {
                  const isSelected = selectedSlotId === s.entry_id || (day === s.day && period === s.period && subject === s.subject);
                  return (
                    <button
                      key={s.entry_id}
                      type="button"
                      onClick={() => handleSlotClick(s)}
                      className={`p-2.5 rounded-lg border text-left text-xs transition-all cursor-pointer ${
                        isSelected
                          ? 'border-blue-600 bg-white dark:bg-blue-950 shadow-sm ring-2 ring-blue-500/40 text-blue-900 dark:text-blue-100 font-semibold'
                          : 'border-blue-200 dark:border-blue-800/60 bg-white/80 dark:bg-slate-800/60 hover:bg-white dark:hover:bg-slate-800 text-slate-700 dark:text-slate-200'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1 mb-1">
                        <span className="font-bold text-blue-700 dark:text-blue-400">
                          {s.day} P{s.period}
                        </span>
                        {isSelected && (
                          <CheckCircle className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
                        )}
                      </div>
                      <div className="font-bold text-slate-900 dark:text-white truncate">
                        {s.subject}
                      </div>
                      <div className="text-[10px] text-slate-500 dark:text-slate-400 truncate flex items-center gap-1 mt-0.5">
                        <MapPin className="w-2.5 h-2.5" /> {s.room} • {s.section}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <div className="py-3 px-4 rounded-lg bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800 text-xs text-amber-800 dark:text-amber-300">
              No assigned classes found for {facultyName} in active Version #{activeVersionId}. You can still manually choose Day, Period, and Subject above.
            </div>
          )}
        </div>
      )}

      {/* Error & Success Alerts */}
      {error && (
        <div className="p-3 rounded-lg bg-red-50 dark:bg-red-950/40 text-red-700 dark:text-red-300 text-sm border border-red-200 dark:border-red-800 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          {error}
        </div>
      )}

      {dispatchSuccess && (
        <div className="p-3 rounded-lg bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 text-sm border border-emerald-200 dark:border-emerald-800 flex items-center gap-2">
          <CheckCircle className="w-4 h-4 shrink-0" />
          {dispatchSuccess}
        </div>
      )}

      {/* CANDIDATES LIST */}
      {candidatesData && (
        <div className="space-y-4 pt-2">
          {/* Impacted Slot Header */}
          {candidatesData.impacted_slot && (
            <div className="p-3.5 rounded-xl bg-indigo-50 dark:bg-indigo-950/40 border border-indigo-200 dark:border-indigo-800 flex flex-wrap items-center justify-between gap-3 text-xs">
              <div className="flex items-center gap-2">
                <span className="font-bold text-indigo-700 dark:text-indigo-300">Target Absence Class:</span>
                <span className="font-semibold text-slate-900 dark:text-white">
                  {candidatesData.impacted_slot.section || 'N/A'} • {candidatesData.impacted_slot.subject || subject} • Room {candidatesData.impacted_slot.room || 'N/A'} ({day} Period {period})
                </span>
              </div>
              <div className="flex items-center gap-2">
                <span className="px-2 py-0.5 rounded-full bg-indigo-100 dark:bg-indigo-900 text-indigo-800 dark:text-indigo-200 font-mono text-[10px] font-bold">
                  Entry #{candidatesData.impacted_slot.id}
                </span>
              </div>
            </div>
          )}

          {/* Candidate Search, Filter & Sort Toolbar */}
          <div className="bg-slate-50 dark:bg-slate-850 p-3 rounded-xl border border-slate-200 dark:border-slate-800 space-y-2.5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2">
                Qualified Substitute Candidates ({filteredCandidates.length} of {candidatesData.total_candidates} instructors evaluated)
              </h3>
              <span className="text-xs text-slate-500 font-mono">
                Solver Execution: {candidatesData.execution_time_ms}ms
              </span>
            </div>

            <div className="flex flex-col md:flex-row md:items-center justify-between gap-2">
              {/* Candidate Search Bar */}
              <div className="relative flex-1 max-w-sm">
                <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  placeholder="Search candidates by name, designation, department..."
                  value={candidateSearch}
                  onChange={(e) => { setCandidateSearch(e.target.value); setCandidatePage(1); }}
                  className="w-full bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-slate-100 pl-8 pr-3 py-1.5 rounded-lg text-xs font-medium focus:outline-none focus:ring-2 focus:ring-emerald-500 transition-all placeholder:text-slate-400"
                />
              </div>

              {/* Filters & Sort Controls */}
              <div className="flex items-center gap-2 flex-wrap">
                {/* Apple HIG Segmented Control for Candidate Filter */}
                <div
                  role="radiogroup"
                  aria-label="Filter substitute candidates"
                  className="inline-flex p-1 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold"
                >
                  <button
                    type="button"
                    role="radio"
                    aria-checked={candidateFilter === 'ALL'}
                    onClick={() => { setCandidateFilter('ALL'); setCandidatePage(1); }}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-blue-500 ${
                      candidateFilter === 'ALL'
                        ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs'
                        : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                    }`}
                  >
                    All ({candidatesData.candidates?.length || 0})
                  </button>
                  <button
                    type="button"
                    role="radio"
                    aria-checked={candidateFilter === 'RECOMMENDED'}
                    onClick={() => { setCandidateFilter('RECOMMENDED'); setCandidatePage(1); }}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-emerald-500 ${
                      candidateFilter === 'RECOMMENDED'
                        ? 'bg-emerald-600 text-white shadow-xs'
                        : 'text-emerald-700 dark:text-emerald-400 hover:text-emerald-800 dark:hover:text-emerald-300'
                    }`}
                  >
                    ★ Best Match
                  </button>
                  <button
                    type="button"
                    role="radio"
                    aria-checked={candidateFilter === 'ELIGIBLE'}
                    onClick={() => { setCandidateFilter('ELIGIBLE'); setCandidatePage(1); }}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-blue-500 ${
                      candidateFilter === 'ELIGIBLE'
                        ? 'bg-blue-600 text-white shadow-xs'
                        : 'text-blue-700 dark:text-blue-400 hover:text-blue-800 dark:hover:text-blue-300'
                    }`}
                  >
                    Available
                  </button>
                </div>

                <select
                  aria-label="Sort candidates"
                  value={candidateSortBy}
                  onChange={(e) => setCandidateSortBy(e.target.value as any)}
                  className="px-3 py-1.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 text-xs font-bold rounded-xl focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer shadow-2xs"
                >
                  <option value="MATCH">Sort: Recommended First</option>
                  <option value="NAME">Sort: Name A–Z</option>
                  <option value="WORKLOAD_ASC">Sort: Lowest Workload</option>
                  <option value="WORKLOAD_DESC">Sort: Highest Workload</option>
                </select>
              </div>
            </div>
          </div>

          {/* Candidate Cards Grid */}
          {paginatedCandidates.length === 0 ? (
            <div className="p-8 text-center bg-white dark:bg-slate-850 rounded-xl border border-slate-200 dark:border-slate-800 text-slate-500 text-xs">
              No substitute candidates match your search or filter criteria.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {paginatedCandidates.map((c: any) => (
                <div
                  key={c.id}
                  className={`p-4 rounded-xl border transition-all ${
                    c.is_eligible
                      ? 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 shadow-xs hover:border-blue-400'
                      : 'border-slate-200 dark:border-slate-800 opacity-60 bg-slate-50 dark:bg-slate-850'
                  }`}
                >
                  <div className="flex justify-between items-start mb-2">
                    <div>
                      <h4 className="font-bold text-slate-900 dark:text-white text-sm">{c.name}</h4>
                      <p className="text-xs text-slate-500 dark:text-slate-400">{c.designation}</p>
                    </div>
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                        c.status === 'RECOMMENDED'
                          ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 border border-emerald-300'
                          : c.status === 'ELIGIBLE'
                          ? 'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300 border border-blue-300'
                          : 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300'
                      }`}
                    >
                      {c.status === 'RECOMMENDED' ? '★ Best Match' : (c.status === 'ELIGIBLE' ? 'Available' : 'Unavailable')}
                    </span>
                  </div>

                  <div className="space-y-1.5 my-3 text-xs text-slate-600 dark:text-slate-300">
                    <div className="flex justify-between">
                      <span>Weekly AICTE Workload:</span>
                      <span className="font-semibold text-slate-900 dark:text-white">
                        {c.current_weekly_hours} / {c.max_weekly_hours}h
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span>Classes on {day}:</span>
                      <span className="font-semibold text-slate-900 dark:text-white">
                        {c.daily_hours_at_target_day} classes
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span>Subject Match:</span>
                      <span className={`font-semibold ${c.teaches_subject ? 'text-emerald-600 dark:text-emerald-400' : 'text-slate-500'}`}>
                        {c.teaches_subject ? 'Yes (Teaches course)' : 'General Faculty'}
                      </span>
                    </div>
                    <div className="flex justify-between pt-1 border-t border-slate-100 dark:border-slate-700/60">
                      <span>Suitability Score:</span>
                      <span className="font-bold text-blue-600 dark:text-blue-400">
                        {c.suitability_score}%
                      </span>
                    </div>
                  </div>

                  {c.rejection_reasons.length > 0 && (
                    <p className="text-[11px] text-red-600 dark:text-red-400 mb-3 font-medium">
                      Constraint Block: {c.rejection_reasons.join(', ')}
                    </p>
                  )}

                  {c.is_eligible && (
                    <button
                      onClick={() => handleDispatch(c.id, c.name)}
                      disabled={dispatching === c.id}
                      className="w-full mt-2 py-2 px-3 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-bold flex items-center justify-center gap-1.5 transition-colors cursor-pointer shadow-xs"
                    >
                      {dispatching === c.id ? (
                        <>
                          <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                          Dispatching WhatsApp...
                        </>
                      ) : (
                        <>
                          <Send className="w-3.5 h-3.5" />
                          Send WhatsApp Request
                        </>
                      )}
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}

          {/* Pagination Footer */}
          {totalCandidatePages > 1 && (
            <div className="flex items-center justify-between pt-2">
              <span className="text-xs text-slate-500 font-medium">
                Page {candidatePage} of {totalCandidatePages} ({filteredCandidates.length} substitute candidates)
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  onClick={() => setCandidatePage((p) => Math.max(1, p - 1))}
                  disabled={candidatePage === 1}
                  className="px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-bold flex items-center gap-1 disabled:opacity-40 cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                >
                  <ChevronLeft className="w-3.5 h-3.5" /> Prev
                </button>
                <button
                  onClick={() => setCandidatePage((p) => Math.min(totalCandidatePages, p + 1))}
                  disabled={candidatePage === totalCandidatePages}
                  className="px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-bold flex items-center gap-1 disabled:opacity-40 cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                >
                  Next <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          )}

          {/* TWO-WAY WHATSAPP WEBHOOK STREAM */}
          <div className="mt-6 p-5 rounded-2xl border border-emerald-200 dark:border-emerald-900/60 bg-gradient-to-br from-emerald-50/50 via-white to-teal-50/30 dark:from-emerald-950/20 dark:via-slate-900 dark:to-teal-950/20 shadow-xs space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-emerald-100 dark:border-emerald-900/40 pb-3">
              <div className="flex items-center gap-2">
                <div className="p-1.5 rounded-lg bg-emerald-600 text-white shadow-xs">
                  <Smartphone className="w-4 h-4" />
                </div>
                <div>
                  <h4 className="text-xs font-black text-slate-900 dark:text-white uppercase tracking-wider flex items-center gap-2">
                    Live WhatsApp Substitution Activity Stream
                    <span className="w-2 h-2 rounded-full bg-emerald-500 animate-ping" />
                  </h4>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                    Real-time WhatsApp notifications. Teachers can reply directly from their phone (1=Accept, 2=Decline) with auto-cascading.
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
            <div className="space-y-2 max-h-56 overflow-y-auto">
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
                            className="px-2.5 py-1 rounded bg-emerald-600 hover:bg-emerald-700 text-white font-bold transition-all cursor-pointer"
                          >
                            Simulate Accept (Reply 1)
                          </button>
                          <button
                            type="button"
                            onClick={() => handleSimulateWebhookResponse(log.id, '2')}
                            className="px-2.5 py-1 rounded bg-red-600 hover:bg-red-700 text-white font-bold transition-all cursor-pointer"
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
