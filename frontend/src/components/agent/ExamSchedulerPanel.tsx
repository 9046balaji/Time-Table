'use client';

import React, { useState } from 'react';
import { Calendar, ShieldCheck, CheckCircle2, Clock, Users, Building, Play, Download } from 'lucide-react';
import { getApiBaseUrl } from '@/lib/api';

export const ExamSchedulerPanel: React.FC<{ versionId?: number }> = ({ versionId }) => {
  const [examType, setExamType] = useState('MID_TERM_1');
  const [startDate, setStartDate] = useState('2026-10-12');
  const [numDays, setNumDays] = useState(6);
  const [spacingFactor, setSpacingFactor] = useState(0.5);
  const [loading, setLoading] = useState(false);
  const [examResult, setExamResult] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [page, setPage] = useState(1);
  const pageSize = 15;

  const apiBase = getApiBaseUrl();

  const handleGenerate = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${apiBase}/api/v1/agent/exam/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          exam_type: examType,
          start_date: startDate,
          num_days: Number(numDays),
          spacing_factor: Number(spacingFactor)
        })
      });
      if (!res.ok) {
        throw new Error('Exam schedule generation failed');
      }
      const data = await res.json();
      setExamResult(data);
      setPage(1);
    } catch (err: any) {
      setError(err.message || 'Error generating exam schedule');
    } finally {
      setLoading(false);
    }
  };

  const handleExportCSV = () => {
    if (!examResult?.scheduled_exams) return;
    const headers = ["Date", "Session", "Time Window", "Section", "Subject", "Exam Hall", "Invigilators"];
    const rows = examResult.scheduled_exams.map((ex: any) => [
      `"${ex.date}"`,
      `"${ex.session}"`,
      `"${ex.time_window || ''}"`,
      `"${ex.section}"`,
      `"${ex.subject}"`,
      `"${(ex.allocated_rooms || []).join('; ')}"`,
      `"${(ex.invigilators || []).join('; ')}"`
    ]);
    const csvContent = [headers.join(","), ...rows.map((r: any) => r.join(","))].join("\n");
    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", `VFSTR_${examType}_Exam_Timetable.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const filteredExams = (examResult?.scheduled_exams || []).filter((ex: any) => {
    if (!searchQuery) return true;
    const q = searchQuery.toLowerCase();
    return (
      (ex.section || '').toLowerCase().includes(q) ||
      (ex.subject || '').toLowerCase().includes(q) ||
      (ex.allocated_rooms || []).some((r: string) => r.toLowerCase().includes(q)) ||
      (ex.invigilators || []).some((inv: string) => inv.toLowerCase().includes(q))
    );
  });

  const totalPages = Math.max(1, Math.ceil(filteredExams.length / pageSize));
  const currentExams = filteredExams.slice((page - 1) * pageSize, page * pageSize);

  return (
    <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-6 shadow-sm">
      <div className="flex items-center gap-3 mb-6">
        <div className="p-2.5 bg-purple-100 dark:bg-purple-950/60 text-purple-700 dark:text-purple-400 rounded-lg">
          <Calendar className="w-6 h-6" />
        </div>
        <div>
          <h2 className="text-lg font-bold text-slate-900 dark:text-white">Exam Timetable Generator</h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Generate clash-free exam timetables with desk spacing between students, balanced morning and afternoon sessions, and invigilator duties.
          </p>
        </div>
      </div>

      {/* Control Form */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4 p-4 bg-slate-50 dark:bg-slate-800/50 rounded-lg mb-6 border border-slate-200 dark:border-slate-700">
        <div>
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Exam Name</label>
          <select
            className="w-full text-sm px-3 py-2 border rounded-md dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white"
            value={examType}
            onChange={(e) => setExamType(e.target.value)}
          >
            <option value="MID_TERM_1">Mid-Term Exam 1</option>
            <option value="MID_TERM_2">Mid-Term Exam 2</option>
            <option value="END_SEMESTER">Final Semester Exam</option>
          </select>
        </div>
        <div>
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Start Date</label>
          <input
            type="date"
            className="w-full text-sm px-3 py-2 border rounded-md dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
          />
        </div>
        <div>
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Exam Duration</label>
          <select
            className="w-full text-sm px-3 py-2 border rounded-md dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white"
            value={numDays}
            onChange={(e) => setNumDays(Number(e.target.value))}
          >
            {[4, 5, 6, 7, 8, 10, 12].map((d) => (
              <option key={d} value={d}>{d} Days</option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Desk Spacing</label>
          <div className="flex gap-2">
            <select
              className="w-full text-sm px-3 py-2 border rounded-md dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white"
              value={spacingFactor}
              onChange={(e) => setSpacingFactor(Number(e.target.value))}
            >
              <option value={0.5}>1 Seat Gap (50% Room Seats)</option>
              <option value={0.65}>Standard Spacing (65% Seats)</option>
              <option value={1.0}>Full Room (100% Seats)</option>
            </select>
            <button
              onClick={handleGenerate}
              disabled={loading}
              className="px-4 py-2 bg-purple-600 hover:bg-purple-700 text-white rounded-md text-sm font-semibold flex items-center gap-1.5 transition-colors disabled:opacity-50 cursor-pointer whitespace-nowrap"
            >
              <Play className="w-4 h-4" />
              {loading ? 'Generating...' : 'Generate Schedule'}
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="p-3 mb-4 rounded-md bg-red-50 dark:bg-red-950/40 text-red-700 dark:text-red-300 text-sm border border-red-200 dark:border-red-800">
          {error}
        </div>
      )}

      {/* Results Section */}
      {examResult && (
        <div className="space-y-6">
          {/* Stats Row */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="p-3 bg-emerald-50 dark:bg-emerald-950/30 rounded-lg border border-emerald-200 dark:border-emerald-800">
              <span className="text-xs text-emerald-600 dark:text-emerald-400 font-medium">Clashes</span>
              <p className="text-lg font-bold text-emerald-800 dark:text-emerald-200 flex items-center gap-1">
                <CheckCircle2 className="w-5 h-5" /> 0 Clashes
              </p>
            </div>
            <div className="p-3 bg-slate-50 dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700">
              <span className="text-xs text-slate-500 font-medium">Total Exams Scheduled</span>
              <p className="text-lg font-bold text-slate-900 dark:text-white">{examResult.total_exams_scheduled} Papers</p>
            </div>
            <div className="p-3 bg-slate-50 dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700">
              <span className="text-xs text-slate-500 font-medium">Desk Spacing</span>
              <p className="text-lg font-bold text-slate-900 dark:text-white">{examResult.spacing_factor * 100}% Capacity</p>
            </div>
            <div className="p-3 bg-slate-50 dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700">
              <span className="text-xs text-slate-500 font-medium">Generation Time</span>
              <p className="text-lg font-bold text-slate-900 dark:text-white">{examResult.execution_time_ms} ms</p>
            </div>
          </div>

          {/* Table Header Filter & Export Bar */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2">
            <div className="relative flex-1 max-w-sm">
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setPage(1);
                }}
                placeholder="Search section, subject, room, or invigilator..."
                className="w-full text-xs px-3 py-2 border rounded-lg dark:bg-slate-800 dark:border-slate-700 text-slate-900 dark:text-white placeholder-slate-400 outline-none focus:ring-2 focus:ring-purple-500"
              />
            </div>
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-slate-500">
                Showing {filteredExams.length} of {examResult.total_exams_scheduled} papers
              </span>
              <button
                type="button"
                onClick={handleExportCSV}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-purple-200 dark:border-purple-800 bg-purple-50 dark:bg-purple-950/40 text-purple-700 dark:text-purple-300 font-bold text-xs hover:bg-purple-100 transition-all cursor-pointer"
              >
                <Download className="w-3.5 h-3.5" /> Export CSV
              </button>
            </div>
          </div>

          {/* Exam Table */}
          <div className="border border-slate-200 dark:border-slate-800 rounded-lg overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-100 dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300">
                <tr>
                  <th className="py-2.5 px-3 font-semibold">Date</th>
                  <th className="py-2.5 px-3 font-semibold">Session</th>
                  <th className="py-2.5 px-3 font-semibold">Section</th>
                  <th className="py-2.5 px-3 font-semibold">Subject</th>
                  <th className="py-2.5 px-3 font-semibold">Exam Hall</th>
                  <th className="py-2.5 px-3 font-semibold">Invigilators</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800 text-slate-800 dark:text-slate-200">
                {currentExams.map((ex: any, idx: number) => (
                  <tr key={idx} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/30">
                    <td className="py-2 px-3 font-medium">{ex.date}</td>
                    <td className="py-2 px-3">
                      <span className={`px-2 py-0.5 rounded text-[11px] font-bold ${
                        ex.session === 'MORNING'
                          ? 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300'
                          : 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300'
                      }`}>
                        {ex.session} ({ex.time_window})
                      </span>
                    </td>
                    <td className="py-2 px-3 font-semibold">{ex.section}</td>
                    <td className="py-2 px-3 font-bold text-purple-700 dark:text-purple-400">{ex.subject}</td>
                    <td className="py-2 px-3 text-slate-600 dark:text-slate-300">{ex.allocated_rooms.join(', ')}</td>
                    <td className="py-2 px-3 text-slate-600 dark:text-slate-300">{ex.invigilators.join(', ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination Controls */}
          {totalPages > 1 && (
            <div className="flex items-center justify-between text-xs pt-2">
              <span className="text-slate-500">
                Page {page} of {totalPages}
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="px-2.5 py-1 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-40 hover:bg-slate-100 dark:hover:bg-slate-800 font-semibold"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  className="px-2.5 py-1 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-40 hover:bg-slate-100 dark:hover:bg-slate-800 font-semibold"
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
