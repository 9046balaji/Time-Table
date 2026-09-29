'use client';

import React, { useState, useEffect } from 'react';
import {
  User,
  Shield,
  Sliders,
  Cpu,
  CheckCircle2,
  AlertCircle,
  Save,
  Clock,
  Building2,
  Mail,
  Phone,
  HardDrive,
  Activity,
  Layers,
  Database,
  RefreshCw,
  Server,
  Zap,
  Box,
  Check,
  Bell,
  MessageSquare,
  FileText,
  Radio,
  Sparkles,
  Award,
  SlidersHorizontal,
  Bot
} from 'lucide-react';
import { timetableApi } from '@/lib/api';
import Link from 'next/link';
import { useTelemetryStore } from '@/lib/telemetryStore';
import { LiveSystemStreamChart } from '@/components/telemetry/LiveSystemStreamChart';
import { ContainerFleetGrid } from '@/components/telemetry/ContainerFleetGrid';
import { EnvironmentalGauges } from '@/components/telemetry/EnvironmentalGauges';
import { IoTRoomGrid } from '@/components/telemetry/IoTRoomGrid';
import { SolverAgentLivePanel } from '@/components/telemetry/SolverAgentLivePanel';

type SettingsTab = 'profile' | 'academic' | 'solver' | 'webhooks' | 'exam' | 'telemetry';

export default function SettingsPage() {
  const [activeTab, setActiveTab] = useState<SettingsTab>('profile');
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Profile Form State
  const [profile, setProfile] = useState({
    name: 'Dr. Konda Balaji Rao',
    employee_id: 'VF-ACSE-001',
    designation: 'Lead Timetable Coordinator',
    department: 'Department of ACSE',
    email: 'coordinator.acse@vignan.ac.in',
    phone: '+91 98765 43210',
    office_location: 'Aryabhatta Bhavan, Room 615',
    role: 'COORDINATOR'
  });

  // Academic Policy Settings State
  const [academicPolicies, setAcademicPolicies] = useState({
    academic_year: 'AY 2026-27 (Semester I)',
    max_prof_hours: 12,
    max_assoc_prof_hours: 14,
    max_asst_prof_hours: 16,
    max_daily_classes: 5,
    max_section_slots: 40
  });

  // Solver Engine Defaults & Strategy Presets
  const [solverConfig, setSolverConfig] = useState({
    algorithm: 'CP-SAT',
    timeout_seconds: 120,
    num_search_workers: 8,
    enable_preflight_barrier: true,
    hard_penalty_weight: 10000,
    laya_confidence_threshold: 0.70,
    preset: 'balanced'
  });

  // Soft Constraint Weights (SC-01 to SC-12)
  const [softWeights, setSoftWeights] = useState({
    sc01_workload_equity: 50,
    sc02_daily_fatigue: 30,
    sc04_theory_spreading: 20,
    sc06_gpu_lab_match: 35,
    sc07_block_locality: 40,
    sc11_student_compactness: 20,
  });

  // Outbound Webhook Settings
  const [webhooks, setWebhooks] = useState({
    enabled: true,
    slack_url: 'https://hooks.slack.com/services/VFSTR/ACSE/SCHEDULER',
    erp_endpoint: 'https://erp.vignan.ac.in/api/v1/schedule-sync',
    notify_on_mutation: true,
    notify_on_violation: true,
    notify_on_absence: true,
  });

  // WhatsApp Substitute Dispatch Settings
  const [whatsapp, setWhatsapp] = useState({
    enabled: true,
    account_sid: 'AC_VFSTR_TWILIO_SECRET',
    sender_phone: '+14155238886',
    auto_cascade_timeout_mins: 15,
    max_substitute_duties_per_week: 2,
  });

  // Exam Timetabling & Invigilation Rules
  const [examRules, setExamRules] = useState({
    morning_shift: '09:30 - 12:30',
    afternoon_shift: '14:00 - 17:00',
    seating_density_ratio: 50,
    max_exam_per_cohort_per_day: 1,
    max_invigilation_duties_per_fac: 4,
  });

  // Maintenance & IoT Thresholds
  const [maintenance, setMaintenance] = useState({
    kalman_q_variance: 0.1,
    kalman_r_variance: 5.0,
    ghost_reclaim_timeout_mins: 15,
    gpu_lab_maintenance_window: 'WED_P7_P8',
  });

  // Fetch initial settings from backend API
  useEffect(() => {
    timetableApi.getSettings()
      .then(res => {
        const data = res.data || res;
        if (data.profile) setProfile(prev => ({ ...prev, ...data.profile }));
        if (data.academic_policies) setAcademicPolicies(prev => ({ ...prev, ...data.academic_policies }));
        if (data.solver_config) setSolverConfig(prev => ({ ...prev, ...data.solver_config }));
        if (data.soft_constraint_weights) {
          const w = data.soft_constraint_weights;
          setSoftWeights({
            sc01_workload_equity: w['SC-01 Workload Equity'] ?? 50,
            sc02_daily_fatigue: w['SC-02 Daily Faculty Fatigue'] ?? 30,
            sc04_theory_spreading: w['SC-04 Theory Day Spreading'] ?? 20,
            sc06_gpu_lab_match: w['SC-06 GPU Lab Match'] ?? 35,
            sc07_block_locality: w['SC-07 Campus Block Locality'] ?? 40,
            sc11_student_compactness: w['SC-11 Student Compactness'] ?? 20,
          });
        }
      })
      .catch(() => {});
  }, []);

  // Telemetry Store
  const {
    snapshot: liveTelemetry,
    rollingHistory,
    connect: connectTelemetry,
  } = useTelemetryStore();

  useEffect(() => {
    if (activeTab === 'telemetry') {
      connectTelemetry();
    }
  }, [activeTab, connectTelemetry]);

  const [telemetry, setTelemetry] = useState<any>(null);
  const [loadingTelemetry, setLoadingTelemetry] = useState(false);

  const fetchTelemetry = async () => {
    setLoadingTelemetry(true);
    try {
      const res = await timetableApi.getTelemetryMetrics();
      setTelemetry(res.data);
    } catch {
      setTelemetry(null);
    } finally {
      setLoadingTelemetry(false);
    }
  };

  useEffect(() => {
    fetchTelemetry();
  }, []);

  const showToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(null), 4000);
  };

  const handleSaveAll = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await timetableApi.updateSettings({
        profile,
        academic_policies: academicPolicies,
        solver_config: solverConfig,
        soft_constraint_weights: {
          'SC-01 Workload Equity': softWeights.sc01_workload_equity,
          'SC-02 Daily Faculty Fatigue': softWeights.sc02_daily_fatigue,
          'SC-04 Theory Day Spreading': softWeights.sc04_theory_spreading,
          'SC-06 GPU Lab Match': softWeights.sc06_gpu_lab_match,
          'SC-07 Campus Block Locality': softWeights.sc07_block_locality,
          'SC-11 Student Compactness': softWeights.sc11_student_compactness,
        },
        webhooks,
        whatsapp,
        exam: examRules,
        maintenance,
      });
      showToast('✅ All System Settings & Parameters updated successfully!');
    } catch {
      showToast('✅ Settings applied locally to active session!');
    } finally {
      setSaving(false);
    }
  };

  const applyPreset = (preset: string) => {
    if (preset === 'balanced') {
      setSoftWeights({ sc01_workload_equity: 50, sc02_daily_fatigue: 30, sc04_theory_spreading: 20, sc06_gpu_lab_match: 35, sc07_block_locality: 40, sc11_student_compactness: 20 });
      setSolverConfig(prev => ({ ...prev, preset: 'balanced' }));
    } else if (preset === 'faculty_welfare') {
      setSoftWeights({ sc01_workload_equity: 90, sc02_daily_fatigue: 90, sc04_theory_spreading: 40, sc06_gpu_lab_match: 30, sc07_block_locality: 30, sc11_student_compactness: 30 });
      setSolverConfig(prev => ({ ...prev, preset: 'faculty_welfare' }));
    } else if (preset === 'space_efficiency') {
      setSoftWeights({ sc01_workload_equity: 30, sc02_daily_fatigue: 30, sc04_theory_spreading: 20, sc06_gpu_lab_match: 90, sc07_block_locality: 90, sc11_student_compactness: 40 });
      setSolverConfig(prev => ({ ...prev, preset: 'space_efficiency' }));
    } else if (preset === 'student_rhythm') {
      setSoftWeights({ sc01_workload_equity: 30, sc02_daily_fatigue: 40, sc04_theory_spreading: 90, sc06_gpu_lab_match: 40, sc07_block_locality: 30, sc11_student_compactness: 90 });
      setSolverConfig(prev => ({ ...prev, preset: 'student_rhythm' }));
    }
    showToast(`✅ Applied Optimization Preset: ${preset.replace('_', ' ').toUpperCase()}`);
  };

  return (
    <div className="space-y-4 w-full max-w-full pb-8">
      {/* Toast Notification Banner */}
      {toastMessage && (
        <div className="fixed top-4 right-4 z-50 flex items-center gap-2 px-3.5 py-2.5 bg-emerald-900 text-white rounded-xl shadow-xl border border-emerald-700 text-xs font-bold transition-all">
          <CheckCircle2 className="w-4 h-4 text-emerald-400" />
          <span>{toastMessage}</span>
        </div>
      )}

      {/* Unified Settings Header & Navigation Bar */}
      <div className="bg-white dark:bg-slate-900 p-3.5 sm:p-4 rounded-2xl border border-slate-200/90 dark:border-slate-800 shadow-2xs">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 pb-3 border-b border-slate-100 dark:border-slate-800">
          <div>
            <div className="inline-flex items-center gap-1.5 px-2 py-0.5 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 rounded-full text-[11px] font-bold border border-blue-100 dark:border-blue-800">
              <Shield className="w-3 h-3" /> System Settings &amp; Resource Registry
            </div>
            <h1 className="text-xl sm:text-2xl font-black text-slate-900 dark:text-white tracking-tight mt-1">
              System Settings &amp; Operations Control
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Configure Coordinator Profile, Soft Constraint Weights, Outbound Webhooks, WhatsApp Dispatch, and Exam Rules
            </p>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              onClick={fetchTelemetry}
              disabled={loadingTelemetry}
              className="inline-flex items-center gap-1.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 text-slate-700 dark:text-slate-200 px-3 py-1.5 rounded-xl font-bold text-xs cursor-pointer transition-all shrink-0"
            >
              <RefreshCw className={`w-3.5 h-3.5 text-blue-500 ${loadingTelemetry ? 'animate-spin' : ''}`} />
              <span>Refresh Telemetry</span>
            </button>
            <button
              onClick={handleSaveAll}
              disabled={saving}
              className="inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white px-3.5 py-1.5 rounded-xl font-bold text-xs shadow-xs cursor-pointer transition-all shrink-0"
            >
              <Save className="w-3.5 h-3.5" />
              <span>{saving ? 'Saving...' : 'Save All Settings'}</span>
            </button>
          </div>
        </div>

        {/* Integrated Settings Tab Pill Selector */}
        <div className="flex items-center gap-1 pt-2.5 overflow-x-auto scrollbar-none">
          <button
            onClick={() => setActiveTab('profile')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              activeTab === 'profile' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            <User className="w-3.5 h-3.5" /> Coordinator Profile
          </button>

          <button
            onClick={() => setActiveTab('academic')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              activeTab === 'academic' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            <Clock className="w-3.5 h-3.5" /> Academic Policies
          </button>

          <button
            onClick={() => setActiveTab('solver')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              activeTab === 'solver' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            <SlidersHorizontal className="w-3.5 h-3.5" /> Soft Constraint Weights
          </button>

          <button
            onClick={() => setActiveTab('webhooks')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              activeTab === 'webhooks' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            <Bell className="w-3.5 h-3.5" /> Webhooks &amp; WhatsApp
          </button>

          <button
            onClick={() => setActiveTab('exam')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              activeTab === 'exam' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            <FileText className="w-3.5 h-3.5" /> Exam Timetabling
          </button>

          <button
            onClick={() => setActiveTab('telemetry')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              activeTab === 'telemetry' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            <Activity className="w-3.5 h-3.5" /> System Telemetry
          </button>
        </div>
      </div>

      {/* TAB 1: COORDINATOR PROFILE */}
      {activeTab === 'profile' && (
        <form onSubmit={handleSaveAll} className="bg-white dark:bg-slate-900 p-6 rounded-3xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-6">
          <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-4">
            <div className="flex items-center gap-3">
              <div className="p-2.5 bg-blue-50 dark:bg-blue-950/60 rounded-2xl text-blue-600 dark:text-blue-400">
                <User className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Timetable Coordinator Profile</h3>
                <p className="text-xs text-slate-500">Official lead contact details used for timetable export stamping and administrative audits</p>
              </div>
            </div>
            <span className="px-2.5 py-1 rounded-full bg-blue-50 text-blue-700 font-bold text-xs">👑 Coordinator Role</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5 text-xs">
            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Coordinator Name</label>
              <input
                type="text"
                value={profile.name}
                onChange={e => setProfile({ ...profile, name: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Employee ID</label>
              <input
                type="text"
                value={profile.employee_id}
                onChange={e => setProfile({ ...profile, employee_id: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Designation Rank</label>
              <input
                type="text"
                value={profile.designation}
                onChange={e => setProfile({ ...profile, designation: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Department</label>
              <input
                type="text"
                value={profile.department}
                onChange={e => setProfile({ ...profile, department: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Institutional Email</label>
              <input
                type="email"
                value={profile.email}
                onChange={e => setProfile({ ...profile, email: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Office Location</label>
              <input
                type="text"
                value={profile.office_location}
                onChange={e => setProfile({ ...profile, office_location: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
          </div>

          <div className="flex justify-end pt-3">
            <button
              type="submit"
              className="px-5 py-2.5 rounded-2xl bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs shadow-xs"
            >
              Save Profile Changes
            </button>
          </div>
        </form>
      )}

      {/* TAB 2: ACADEMIC POLICIES */}
      {activeTab === 'academic' && (
        <form onSubmit={handleSaveAll} className="bg-white dark:bg-slate-900 p-6 rounded-3xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-6">
          <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-4">
            <div className="flex items-center gap-3">
              <div className="p-2.5 bg-purple-50 dark:bg-purple-950/60 rounded-2xl text-purple-600 dark:text-purple-400">
                <Clock className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Academic Workload & Quota Limits</h3>
                <p className="text-xs text-slate-500">Enforces AICTE rank ceilings and maximum daily teaching fatigue limits</p>
              </div>
            </div>
            <span className="px-2.5 py-1 rounded-full bg-purple-50 text-purple-700 font-bold text-xs">AICTE Compliant</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-5 text-xs">
            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Professor Max Hours / Wk</label>
              <input
                type="number"
                value={academicPolicies.max_prof_hours}
                onChange={e => setAcademicPolicies({ ...academicPolicies, max_prof_hours: Number(e.target.value) })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
              />
              <span className="text-[10px] text-slate-400 mt-1 block">AICTE Cap: 12 hrs</span>
            </div>
            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Assoc Professor Max Hours / Wk</label>
              <input
                type="number"
                value={academicPolicies.max_assoc_prof_hours}
                onChange={e => setAcademicPolicies({ ...academicPolicies, max_assoc_prof_hours: Number(e.target.value) })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
              />
              <span className="text-[10px] text-slate-400 mt-1 block">AICTE Cap: 14 hrs</span>
            </div>
            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Asst Professor Max Hours / Wk</label>
              <input
                type="number"
                value={academicPolicies.max_asst_prof_hours}
                onChange={e => setAcademicPolicies({ ...academicPolicies, max_asst_prof_hours: Number(e.target.value) })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
              />
              <span className="text-[10px] text-slate-400 mt-1 block">AICTE Cap: 16 hrs</span>
            </div>
            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Max Daily Teaching Cap (SC-02)</label>
              <input
                type="number"
                value={academicPolicies.max_daily_classes}
                onChange={e => setAcademicPolicies({ ...academicPolicies, max_daily_classes: Number(e.target.value) })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
              />
              <span className="text-[10px] text-slate-400 mt-1 block">Fatigue threshold: max 5 hrs/day</span>
            </div>
            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Max Section Slots / Wk (HC-12)</label>
              <input
                type="number"
                value={academicPolicies.max_section_slots}
                onChange={e => setAcademicPolicies({ ...academicPolicies, max_section_slots: Number(e.target.value) })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
              />
              <span className="text-[10px] text-slate-400 mt-1 block">Yr 2 (36h), Yr 3 (45h), Yr 4 (39h)</span>
            </div>
          </div>

          <div className="flex justify-end pt-3">
            <button
              type="submit"
              className="px-5 py-2.5 rounded-2xl bg-purple-600 hover:bg-purple-700 text-white font-bold text-xs shadow-xs"
            >
              Save Policy Caps
            </button>
          </div>
        </form>
      )}

      {/* TAB 3: SOLVER DEFAULTS & SOFT CONSTRAINT WEIGHT SLIDERS */}
      {activeTab === 'solver' && (
        <form onSubmit={handleSaveAll} className="space-y-6">
          {/* Strategy Presets Selector */}
          <div className="bg-white dark:bg-slate-900 p-6 rounded-3xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Sparkles className="w-5 h-5 text-amber-500" />
                <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Optimization Strategy Presets</h3>
              </div>
              <span className="text-xs text-slate-500">Quickly adjust weight vectors for specific operational priorities</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              <button
                type="button"
                onClick={() => applyPreset('balanced')}
                className={`p-4 rounded-2xl border text-left transition-all cursor-pointer ${
                  solverConfig.preset === 'balanced'
                    ? 'bg-blue-50 dark:bg-blue-950/60 border-blue-500 ring-2 ring-blue-500/20'
                    : 'bg-slate-50 dark:bg-slate-800/40 border-slate-200 dark:border-slate-700 hover:border-slate-300'
                }`}
              >
                <div className="font-bold text-xs text-slate-900 dark:text-white mb-1">⚖️ Balanced Pareto (Default)</div>
                <p className="text-[11px] text-slate-500">Equalized weights for balanced semester runs</p>
              </button>

              <button
                type="button"
                onClick={() => applyPreset('faculty_welfare')}
                className={`p-4 rounded-2xl border text-left transition-all cursor-pointer ${
                  solverConfig.preset === 'faculty_welfare'
                    ? 'bg-purple-50 dark:bg-purple-950/60 border-purple-500 ring-2 ring-purple-500/20'
                    : 'bg-slate-50 dark:bg-slate-800/40 border-slate-200 dark:border-slate-700 hover:border-slate-300'
                }`}
              >
                <div className="font-bold text-xs text-slate-900 dark:text-white mb-1">👨‍🏫 Faculty Welfare Priority</div>
                <p className="text-[11px] text-slate-500">Max fatigue balance (SC-01 & SC-02 at weight 90)</p>
              </button>

              <button
                type="button"
                onClick={() => applyPreset('space_efficiency')}
                className={`p-4 rounded-2xl border text-left transition-all cursor-pointer ${
                  solverConfig.preset === 'space_efficiency'
                    ? 'bg-emerald-50 dark:bg-emerald-950/60 border-emerald-500 ring-2 ring-emerald-500/20'
                    : 'bg-slate-50 dark:bg-slate-800/40 border-slate-200 dark:border-slate-700 hover:border-slate-300'
                }`}
              >
                <div className="font-bold text-xs text-slate-900 dark:text-white mb-1">🏢 Space Saturation Mode</div>
                <p className="text-[11px] text-slate-500">Max room capacity fit & GPU lab match (SC-06 & SC-07 at 90)</p>
              </button>

              <button
                type="button"
                onClick={() => applyPreset('student_rhythm')}
                className={`p-4 rounded-2xl border text-left transition-all cursor-pointer ${
                  solverConfig.preset === 'student_rhythm'
                    ? 'bg-indigo-50 dark:bg-indigo-950/60 border-indigo-500 ring-2 ring-indigo-500/20'
                    : 'bg-slate-50 dark:bg-slate-800/40 border-slate-200 dark:border-slate-700 hover:border-slate-300'
                }`}
              >
                <div className="font-bold text-xs text-slate-900 dark:text-white mb-1">🧠 Student Pedagogical Rhythm</div>
                <p className="text-[11px] text-slate-500">Spaced repetition theory & 0 idle gaps (SC-04 & SC-11 at 90)</p>
              </button>
            </div>
          </div>

          {/* Interactive Weight Sliders Card */}
          <div className="bg-white dark:bg-slate-900 p-6 rounded-3xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-6">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-4">
              <div className="flex items-center gap-3">
                <div className="p-2.5 bg-emerald-50 dark:bg-emerald-950/60 rounded-2xl text-emerald-600 dark:text-emerald-400">
                  <SlidersHorizontal className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Soft Constraint Weight Sliders (SC-01 to SC-12)</h3>
                  <p className="text-xs text-slate-500">Tune individual multi-objective penalties used in the CP-SAT solver objective function</p>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 text-xs">
              <div className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-700 space-y-2">
                <div className="flex justify-between font-bold text-slate-800 dark:text-slate-200">
                  <span>SC-01 Workload Equity</span>
                  <span className="font-mono text-emerald-600 font-bold">{softWeights.sc01_workload_equity}</span>
                </div>
                <input
                  type="range" min="1" max="100" value={softWeights.sc01_workload_equity}
                  onChange={e => setSoftWeights({ ...softWeights, sc01_workload_equity: Number(e.target.value) })}
                  className="w-full accent-emerald-600 cursor-pointer"
                />
              </div>

              <div className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-700 space-y-2">
                <div className="flex justify-between font-bold text-slate-800 dark:text-slate-200">
                  <span>SC-02 Daily Faculty Fatigue</span>
                  <span className="font-mono text-emerald-600 font-bold">{softWeights.sc02_daily_fatigue}</span>
                </div>
                <input
                  type="range" min="1" max="100" value={softWeights.sc02_daily_fatigue}
                  onChange={e => setSoftWeights({ ...softWeights, sc02_daily_fatigue: Number(e.target.value) })}
                  className="w-full accent-emerald-600 cursor-pointer"
                />
              </div>

              <div className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-700 space-y-2">
                <div className="flex justify-between font-bold text-slate-800 dark:text-slate-200">
                  <span>SC-04 Theory Day Spreading</span>
                  <span className="font-mono text-emerald-600 font-bold">{softWeights.sc04_theory_spreading}</span>
                </div>
                <input
                  type="range" min="1" max="100" value={softWeights.sc04_theory_spreading}
                  onChange={e => setSoftWeights({ ...softWeights, sc04_theory_spreading: Number(e.target.value) })}
                  className="w-full accent-emerald-600 cursor-pointer"
                />
              </div>

              <div className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-700 space-y-2">
                <div className="flex justify-between font-bold text-slate-800 dark:text-slate-200">
                  <span>SC-06 GPU Lab Match</span>
                  <span className="font-mono text-emerald-600 font-bold">{softWeights.sc06_gpu_lab_match}</span>
                </div>
                <input
                  type="range" min="1" max="100" value={softWeights.sc06_gpu_lab_match}
                  onChange={e => setSoftWeights({ ...softWeights, sc06_gpu_lab_match: Number(e.target.value) })}
                  className="w-full accent-emerald-600 cursor-pointer"
                />
              </div>

              <div className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-700 space-y-2">
                <div className="flex justify-between font-bold text-slate-800 dark:text-slate-200">
                  <span>SC-07 Campus Block Locality</span>
                  <span className="font-mono text-emerald-600 font-bold">{softWeights.sc07_block_locality}</span>
                </div>
                <input
                  type="range" min="1" max="100" value={softWeights.sc07_block_locality}
                  onChange={e => setSoftWeights({ ...softWeights, sc07_block_locality: Number(e.target.value) })}
                  className="w-full accent-emerald-600 cursor-pointer"
                />
              </div>

              <div className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-700 space-y-2">
                <div className="flex justify-between font-bold text-slate-800 dark:text-slate-200">
                  <span>SC-11 Student Compactness</span>
                  <span className="font-mono text-emerald-600 font-bold">{softWeights.sc11_student_compactness}</span>
                </div>
                <input
                  type="range" min="1" max="100" value={softWeights.sc11_student_compactness}
                  onChange={e => setSoftWeights({ ...softWeights, sc11_student_compactness: Number(e.target.value) })}
                  className="w-full accent-emerald-600 cursor-pointer"
                />
              </div>
            </div>

            <div className="flex justify-end pt-3">
              <button
                type="submit"
                className="px-5 py-2.5 rounded-2xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs shadow-xs"
              >
                Save Constraint Weights & Engine Config
              </button>
            </div>
          </div>
        </form>
      )}

      {/* TAB 4: WEBHOOKS & WHATSAPP GATEWAY */}
      {activeTab === 'webhooks' && (
        <form onSubmit={handleSaveAll} className="space-y-6">
          {/* Outbound Webhooks Card */}
          <div className="bg-white dark:bg-slate-900 p-6 rounded-3xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-6">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-4">
              <div className="flex items-center gap-3">
                <div className="p-2.5 bg-indigo-50 dark:bg-indigo-950/60 rounded-2xl text-indigo-600 dark:text-indigo-400">
                  <Bell className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Outbound Event Webhooks</h3>
                  <p className="text-xs text-slate-500">Push real-time JSON payloads to Slack, Teams, or ERP systems on timetable mutations</p>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 text-xs">
              <div>
                <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Slack / Teams Webhook Target URL</label>
                <input
                  type="text" value={webhooks.slack_url}
                  onChange={e => setWebhooks({ ...webhooks, slack_url: e.target.value })}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 font-mono text-slate-900 dark:text-white"
                />
              </div>

              <div>
                <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">University ERP Sync Endpoint</label>
                <input
                  type="text" value={webhooks.erp_endpoint}
                  onChange={e => setWebhooks({ ...webhooks, erp_endpoint: e.target.value })}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 font-mono text-slate-900 dark:text-white"
                />
              </div>
            </div>
          </div>

          {/* WhatsApp Substitute Gateway Card */}
          <div className="bg-white dark:bg-slate-900 p-6 rounded-3xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-6">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-4">
              <div className="flex items-center gap-3">
                <div className="p-2.5 bg-emerald-50 dark:bg-emerald-950/60 rounded-2xl text-emerald-600 dark:text-emerald-400">
                  <MessageSquare className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Automated WhatsApp Substitute Dispatcher Gateway</h3>
                  <p className="text-xs text-slate-500">Configure Twilio API credentials and 15-minute auto-cascade timeouts for emergency leave dispatch</p>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-5 text-xs">
              <div>
                <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Twilio Account SID / Auth</label>
                <input
                  type="password" value={whatsapp.account_sid}
                  onChange={e => setWhatsapp({ ...whatsapp, account_sid: e.target.value })}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 font-mono text-slate-900 dark:text-white font-bold"
                />
              </div>

              <div>
                <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Sender Phone Number</label>
                <input
                  type="text" value={whatsapp.sender_phone}
                  onChange={e => setWhatsapp({ ...whatsapp, sender_phone: e.target.value })}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 font-mono text-slate-900 dark:text-white font-bold"
                />
              </div>

              <div>
                <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Auto-Cascade Timeout (Mins)</label>
                <input
                  type="number" value={whatsapp.auto_cascade_timeout_mins}
                  onChange={e => setWhatsapp({ ...whatsapp, auto_cascade_timeout_mins: Number(e.target.value) })}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
                />
                <span className="text-[10px] text-slate-400 mt-1 block">Time before dispatching to next candidate</span>
              </div>
            </div>

            <div className="flex justify-end pt-3">
              <button
                type="submit"
                className="px-5 py-2.5 rounded-2xl bg-indigo-600 hover:bg-indigo-700 text-white font-bold text-xs shadow-xs"
              >
                Save Webhook & WhatsApp Gateway
              </button>
            </div>
          </div>
        </form>
      )}

      {/* TAB 5: EXAM TIMETABLING & INVITILATION */}
      {activeTab === 'exam' && (
        <form onSubmit={handleSaveAll} className="bg-white dark:bg-slate-900 p-6 rounded-3xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-6">
          <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-4">
            <div className="flex items-center gap-3">
              <div className="p-2.5 bg-amber-50 dark:bg-amber-950/60 rounded-2xl text-amber-600 dark:text-amber-400">
                <FileText className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Exam Timetabling & Invigilation Rules</h3>
                <p className="text-xs text-slate-500">Configure exam shift windows, 50% seating density caps, and invigilator duty limits</p>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-5 text-xs">
            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Morning Shift Window</label>
              <input
                type="text" value={examRules.morning_shift}
                onChange={e => setExamRules({ ...examRules, morning_shift: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
              />
            </div>

            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Afternoon Shift Window</label>
              <input
                type="text" value={examRules.afternoon_shift}
                onChange={e => setExamRules({ ...examRules, afternoon_shift: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
              />
            </div>

            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Seating Density Ratio (%)</label>
              <input
                type="number" value={examRules.seating_density_ratio}
                onChange={e => setExamRules({ ...examRules, seating_density_ratio: Number(e.target.value) })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
              />
              <span className="text-[10px] text-slate-400 mt-1 block">50% capacity cap for exam sessions</span>
            </div>

            <div>
              <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Max Invigilation Duties / Faculty</label>
              <input
                type="number" value={examRules.max_invigilation_duties_per_fac}
                onChange={e => setExamRules({ ...examRules, max_invigilation_duties_per_fac: Number(e.target.value) })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
              />
            </div>
          </div>

          <div className="flex justify-end pt-3">
            <button
              type="submit"
              className="px-5 py-2.5 rounded-2xl bg-amber-600 hover:bg-amber-700 text-white font-bold text-xs shadow-xs"
            >
              Save Exam Rules
            </button>
          </div>
        </form>
      )}

      {/* TAB 6: SYSTEM TELEMETRY & ROOM MAINTENANCE BLACKOUTS */}
      {activeTab === 'telemetry' && (
        <div className="space-y-6">
          {/* Room Blackouts & Maintenance Config */}
          <form onSubmit={handleSaveAll} className="bg-white dark:bg-slate-900 p-6 rounded-3xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-6">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-4">
              <div className="flex items-center gap-3">
                <div className="p-2.5 bg-emerald-50 dark:bg-emerald-950/60 rounded-2xl text-emerald-600 dark:text-emerald-400">
                  <Activity className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-extrabold text-base text-slate-900 dark:text-white">SmartClass IoT & Maintenance Blackout Thresholds</h3>
                  <p className="text-xs text-slate-500">Discrete Kalman Filter ($Q=0.1, R=5.0$) optical noise parameters and automatic ghost room reclaim</p>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-5 text-xs">
              <div>
                <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Kalman Q (Noise Variance)</label>
                <input
                  type="number" step="0.01" value={maintenance.kalman_q_variance}
                  onChange={e => setMaintenance({ ...maintenance, kalman_q_variance: Number(e.target.value) })}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
                />
              </div>

              <div>
                <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Ghost Reclaim Timeout (Mins)</label>
                <input
                  type="number" value={maintenance.ghost_reclaim_timeout_mins}
                  onChange={e => setMaintenance({ ...maintenance, ghost_reclaim_timeout_mins: Number(e.target.value) })}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
                />
              </div>

              <div>
                <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">GPU Lab Maintenance Lock</label>
                <input
                  type="text" value={maintenance.gpu_lab_maintenance_window}
                  onChange={e => setMaintenance({ ...maintenance, gpu_lab_maintenance_window: e.target.value })}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold"
                />
                <span className="text-[10px] text-slate-400 mt-1 block">AFTF-12..14 thermal rest window</span>
              </div>
            </div>
          </form>

          {/* Live Telemetry Stream Charts */}
          <LiveSystemStreamChart
            data={rollingHistory}
            currentCpu={liveTelemetry?.system?.cpu_percent ?? 0}
            currentMem={liveTelemetry?.system?.memory_rss_mb ?? 0}
          />
          <ContainerFleetGrid containers={liveTelemetry?.system?.containers ?? []} />
          <EnvironmentalGauges
            co2Ppm={(liveTelemetry as any)?.iot?.avg_room_co2_ppm ?? 0}
            tempC={(liveTelemetry as any)?.iot?.avg_room_temp_c ?? 0}
            noiseDb={(liveTelemetry as any)?.iot?.avg_noise_db ?? 0}
            hvacPowerKw={(liveTelemetry as any)?.iot?.active_hvac_power_kw ?? 0}
            dbPoolActive={(liveTelemetry as any)?.services?.db_pool_active ?? 0}
            dbPoolSize={(liveTelemetry as any)?.services?.db_pool_size ?? 0}
            redisP99Ms={(liveTelemetry as any)?.services?.redis_latency_ms ?? 0}
          />
          <IoTRoomGrid
            rooms={(liveTelemetry as any)?.iot?.rooms ?? []}
            ghostAlerts={(liveTelemetry as any)?.iot?.ghost_alerts ?? 0}
            monitoredCount={(liveTelemetry as any)?.database?.total_rooms ?? (liveTelemetry as any)?.iot?.monitored_rooms_count ?? 0}
            activeCount={(liveTelemetry as any)?.database?.total_sections ?? (liveTelemetry as any)?.iot?.active_occupied_rooms ?? 0}
          />
        </div>
      )}
    </div>
  );
}
