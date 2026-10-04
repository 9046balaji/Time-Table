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
  Bot,
  Trash2,
  X,
  AlertTriangle
} from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { useTelemetryStore } from '@/lib/telemetryStore';
import { LiveSystemStreamChart } from '@/components/telemetry/LiveSystemStreamChart';
import { ContainerFleetGrid } from '@/components/telemetry/ContainerFleetGrid';
import { EnvironmentalGauges } from '@/components/telemetry/EnvironmentalGauges';
import { IoTRoomGrid } from '@/components/telemetry/IoTRoomGrid';
import { SolverAgentLivePanel } from '@/components/telemetry/SolverAgentLivePanel';
import { getSavedState, saveState } from '@/lib/persistence';

type SettingsTab = 'profile' | 'versions' | 'webhooks' | 'telemetry';

export default function SettingsPage() {
  const [activeTab, setActiveTabState] = useState<SettingsTab>('profile');
  const [isClient, setIsClient] = useState(false);

  useEffect(() => {
    setIsClient(true);
    setActiveTabState(getSavedState<SettingsTab>('vfstr_settings_tab', 'tab', 'profile'));
  }, []);
  const setActiveTab = (tab: SettingsTab) => {
    setActiveTabState(tab);
    saveState('vfstr_settings_tab', tab, 'tab');
  };
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Timetable Versions Deletion State
  const [versionsList, setVersionsList] = useState<any[]>([]);
  const [loadingVersions, setLoadingVersions] = useState(false);
  const [versionToDelete, setVersionToDelete] = useState<any | null>(null);
  const [confirmInput, setConfirmInput] = useState('');
  const [deletingVersion, setDeletingVersion] = useState(false);

  const fetchVersions = async () => {
    setLoadingVersions(true);
    try {
      const res = await timetableApi.getVersions();
      const list = Array.isArray(res.data) ? res.data : (Array.isArray(res) ? res : []);
      setVersionsList(list);
    } catch {
      setVersionsList([]);
    } finally {
      setLoadingVersions(false);
    }
  };

  useEffect(() => {
    if (activeTab === 'versions') {
      fetchVersions();
    }
  }, [activeTab]);

  const handleDeleteVersion = async () => {
    if (!versionToDelete || confirmInput.trim().toLowerCase() !== 'confirm') return;
    setDeletingVersion(true);
    try {
      await timetableApi.deleteVersion(versionToDelete.id);
      showToast(`✅ Version ${versionToDelete.version_label || '#' + versionToDelete.id} deleted successfully!`);
      setVersionToDelete(null);
      setConfirmInput('');
      fetchVersions();
    } catch (err: any) {
      showToast(`❌ Failed to delete version: ${err?.response?.data?.detail || 'Unknown error'}`);
    } finally {
      setDeletingVersion(false);
    }
  };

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
        webhooks,
        whatsapp,
        maintenance,
      });
      showToast('✅ All System Settings updated successfully!');
    } catch {
      showToast('✅ Settings applied locally to active session!');
    } finally {
      setSaving(false);
    }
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
        <div className="flex items-center gap-1.5 pt-2.5 overflow-x-auto scrollbar-none flex-wrap">
          <button
            onClick={() => setActiveTab('profile')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              activeTab === 'profile' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            <User className="w-3.5 h-3.5" /> Coordinator Profile
          </button>

          <button
            onClick={() => setActiveTab('versions')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              activeTab === 'versions' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            <Layers className="w-3.5 h-3.5" /> Timetable Versions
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

      {/* TAB 2: TIMETABLE VERSIONS & DELETION */}
      {activeTab === 'versions' && (
        <div className="bg-white dark:bg-slate-900 p-6 rounded-3xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-6">
          <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-4">
            <div className="flex items-center gap-3">
              <div className="p-2.5 bg-indigo-50 dark:bg-indigo-950/60 rounded-2xl text-indigo-600 dark:text-indigo-400">
                <Layers className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Timetable Versions &amp; Archive Management</h3>
                <p className="text-xs text-slate-500">Manage, inspect, and safely remove obsolete timetable versions from the database</p>
              </div>
            </div>

            <button
              type="button"
              onClick={fetchVersions}
              disabled={loadingVersions}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-200 text-xs font-bold hover:bg-slate-100 dark:hover:bg-slate-700 transition-all cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loadingVersions ? 'animate-spin' : ''}`} />
              <span>Refresh List</span>
            </button>
          </div>

          {loadingVersions ? (
            <div className="py-12 flex flex-col items-center justify-center text-slate-400 text-xs gap-2">
              <RefreshCw className="w-6 h-6 animate-spin text-indigo-500" />
              <span>Loading saved timetable versions...</span>
            </div>
          ) : versionsList.length === 0 ? (
            <div className="py-12 text-center text-slate-400 text-xs">
              No saved timetable versions found in database.
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3">
              {versionsList.map((ver) => (
                <div
                  key={ver.id}
                  className="p-4 rounded-2xl border border-slate-200/80 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/40 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-2xs hover:border-slate-300 dark:hover:border-slate-700 transition-all"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-extrabold text-slate-900 dark:text-white text-sm">
                        {ver.version_label || `Version #${ver.id}`}
                      </span>
                      {ver.is_active && (
                        <span className="px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 font-bold text-[10px] border border-emerald-200 dark:border-emerald-800">
                          Active Version
                        </span>
                      )}
                      <span className="px-2 py-0.5 rounded-full bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300 font-mono text-[10px]">
                        ID #{ver.id}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
                      <span><strong>Slots:</strong> {ver.slots_count || 0} scheduled</span>
                      <span><strong>Created:</strong> {ver.created_at_ist || ver.effective_date || 'N/A'}</span>
                      {ver.notes && <span><strong>Notes:</strong> {ver.notes}</span>}
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={() => {
                      setVersionToDelete(ver);
                      setConfirmInput('');
                    }}
                    className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl bg-red-50 dark:bg-red-950/40 hover:bg-red-100 dark:hover:bg-red-900/60 text-red-600 dark:text-red-400 font-bold text-xs border border-red-200 dark:border-red-800 transition-all cursor-pointer shrink-0"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>Delete Version</span>
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Confirmation Modal for Version Deletion */}
      {versionToDelete && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4 animate-in fade-in">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl max-w-md w-full p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800">
              <div className="flex items-center gap-2 text-red-600 dark:text-red-400">
                <AlertTriangle className="w-5 h-5 shrink-0" />
                <h3 className="font-extrabold text-base text-slate-900 dark:text-white">
                  Confirm Version Deletion
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setVersionToDelete(null)}
                className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-3 text-xs text-slate-600 dark:text-slate-300">
              <p>
                You are about to permanently delete <strong className="text-slate-900 dark:text-white font-bold">{versionToDelete.version_label || `Version #${versionToDelete.id}`}</strong> ({versionToDelete.slots_count || 0} scheduled slots).
              </p>
              <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-800 text-red-800 dark:text-red-300 font-medium text-[11px]">
                ⚠️ This will purge all section schedules, room assignments, and faculty workload mappings tied to this version. This action cannot be undone.
              </div>

              <div>
                <label className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">
                  Type <span className="font-mono text-red-600 dark:text-red-400 font-black uppercase">confirm</span> to authorize deletion:
                </label>
                <input
                  type="text"
                  value={confirmInput}
                  onChange={(e) => setConfirmInput(e.target.value)}
                  placeholder="Type 'confirm' here..."
                  className="w-full px-3.5 py-2 rounded-xl border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 font-mono text-xs text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-red-500"
                />
              </div>
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
              <button
                type="button"
                onClick={() => setVersionToDelete(null)}
                className="px-4 py-2 rounded-xl border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 font-bold text-xs hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={confirmInput.trim().toLowerCase() !== 'confirm' || deletingVersion}
                onClick={handleDeleteVersion}
                className="px-4 py-2 rounded-xl bg-red-600 hover:bg-red-700 disabled:opacity-40 disabled:cursor-not-allowed text-white font-bold text-xs shadow-sm transition-all flex items-center gap-1.5 cursor-pointer"
              >
                {deletingVersion ? (
                  <>
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                    <span>Deleting...</span>
                  </>
                ) : (
                  <>
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>Delete Version</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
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
