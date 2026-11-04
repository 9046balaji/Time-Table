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
  AlertTriangle,
  QrCode,
  Smartphone,
  Send,
  RotateCcw,
  CheckSquare,
  Square,
  Archive,
  Plus,
  ChevronRight,
  ArrowLeft,
  History,
  ShieldCheck,
  CheckCheck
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

  // Timetable Versions Deletion & Archival State
  const [versionsSubTab, setVersionsSubTab] = useState<'active' | 'archived'>('active');
  const [versionsList, setVersionsList] = useState<any[]>([]);
  const [archivedList, setArchivedList] = useState<any[]>([]);
  const [loadingVersions, setLoadingVersions] = useState(false);
  const [loadingArchived, setLoadingArchived] = useState(false);

  // Batch Selection State
  const [selectedVersionIds, setSelectedVersionIds] = useState<number[]>([]);
  const [selectedArchivedIds, setSelectedArchivedIds] = useState<number[]>([]);

  // Multi-Step Modal State
  const [isDeleteModalOpen, setIsDeleteModalOpen] = useState(false);
  const [deleteModalStep, setDeleteModalStep] = useState<1 | 2>(1);
  const [deleteActionType, setDeleteActionType] = useState<'archive' | 'permanent'>('archive');
  const [versionsToProcess, setVersionsToProcess] = useState<any[]>([]);
  const [confirmInput, setConfirmInput] = useState('');
  const [deletingVersions, setDeletingVersions] = useState(false);
  const [restoringId, setRestoringId] = useState<number | null>(null);
  const [creatingDummies, setCreatingDummies] = useState(false);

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

  const fetchArchivedVersions = async () => {
    setLoadingArchived(true);
    try {
      const res = await timetableApi.getArchivedVersions();
      const list = Array.isArray(res.data) ? res.data : (Array.isArray(res) ? res : []);
      setArchivedList(list);
    } catch {
      setArchivedList([]);
    } finally {
      setLoadingArchived(false);
    }
  };

  useEffect(() => {
    if (activeTab === 'versions') {
      fetchVersions();
      fetchArchivedVersions();
    }
  }, [activeTab]);

  const handleOpenDeleteModal = (targetVersions?: any[]) => {
    const toDelete = targetVersions || versionsList.filter((v) => selectedVersionIds.includes(v.id));
    if (toDelete.length === 0) return;
    setDeleteActionType('archive');
    setVersionsToProcess(toDelete);
    setDeleteModalStep(1);
    setConfirmInput('');
    setIsDeleteModalOpen(true);
  };

  const handleOpenPermanentDeleteModal = (targetBackups?: any[]) => {
    const toPurge = targetBackups || archivedList.filter((b) => selectedArchivedIds.includes(b.backup_id));
    if (toPurge.length === 0) return;
    setDeleteActionType('permanent');
    setVersionsToProcess(toPurge);
    setDeleteModalStep(1);
    setConfirmInput('');
    setIsDeleteModalOpen(true);
  };

  const handleExecuteBatchDelete = async () => {
    if (confirmInput.trim().toLowerCase() !== 'confirm') return;
    setDeletingVersions(true);
    try {
      if (deleteActionType === 'archive') {
        const ids = versionsToProcess.map((v) => v.id);
        await timetableApi.batchDeleteVersions(ids, 'Coordinator');
        showToast(`✅ Successfully moved ${ids.length} version(s) to secure backup storage!`);
        setSelectedVersionIds([]);
      } else {
        const backupIds = versionsToProcess.map((b) => b.backup_id);
        await timetableApi.batchPermanentlyDeleteArchived(backupIds);
        showToast(`🗑️ Permanently purged ${backupIds.length} backup record(s) from database!`);
        setSelectedArchivedIds([]);
      }
      setIsDeleteModalOpen(false);
      setVersionsToProcess([]);
      setConfirmInput('');
      fetchVersions();
      fetchArchivedVersions();
    } catch (err: any) {
      showToast(`❌ Failed to ${deleteActionType === 'archive' ? 'archive' : 'permanently purge'}: ${err?.response?.data?.detail || err?.message || 'Unknown error'}`);
    } finally {
      setDeletingVersions(false);
    }
  };

  const handleRestoreVersion = async (backupId: number, versionLabel: string) => {
    setRestoringId(backupId);
    try {
      await timetableApi.restoreVersion(backupId);
      showToast(`✅ Version '${versionLabel}' successfully restored from backup!`);
      fetchVersions();
      fetchArchivedVersions();
    } catch (err: any) {
      showToast(`❌ Failed to restore version: ${err?.response?.data?.detail || err?.message || 'Unknown error'}`);
    } finally {
      setRestoringId(null);
    }
  };

  const handleBatchRestore = async () => {
    if (selectedArchivedIds.length === 0) return;
    try {
      await timetableApi.batchRestoreVersions(selectedArchivedIds);
      showToast(`✅ Successfully restored ${selectedArchivedIds.length} version(s) from backup storage!`);
      setSelectedArchivedIds([]);
      fetchVersions();
      fetchArchivedVersions();
    } catch (err: any) {
      showToast(`❌ Failed to batch restore: ${err?.response?.data?.detail || err?.message || 'Unknown error'}`);
    }
  };

  const handleCreateDummies = async () => {
    setCreatingDummies(true);
    try {
      const ts = Date.now().toString().slice(-4);
      const names = [
        `DUMMY-TEST-V${ts}-A`,
        `DUMMY-TEST-V${ts}-B`,
        `DUMMY-TEST-V${ts}-C`
      ];
      await timetableApi.createDummyVersions(names);
      showToast(`✨ Created 3 dummy test versions for batch testing!`);
      fetchVersions();
    } catch (err: any) {
      showToast(`❌ Failed to create dummy versions: ${err?.response?.data?.detail || err?.message || 'Unknown error'}`);
    } finally {
      setCreatingDummies(false);
    }
  };

  // Profile Form State
  const [profile, setProfile] = useState({
    name: 'Timetable Coordinator',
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

  // WhatsApp Gateway State (WAHA / Twilio / Console)
  const [gatewayMode, setGatewayMode] = useState<'waha' | 'twilio' | 'console'>('waha');
  const [gatewayStatus, setGatewayStatus] = useState<any>(null);
  const [loadingGateway, setLoadingGateway] = useState(false);
  const [qrKey, setQrKey] = useState<number>(Date.now());
  const [testPhone, setTestPhone] = useState('+91');
  const [sendingTest, setSendingTest] = useState(false);
  const [restartingSession, setRestartingSession] = useState(false);

  // Timetable Schedule Dispatch State
  const [pdfDispatchMode, setPdfDispatchMode] = useState<'modified' | 'all'>('modified');
  const [pdfDispatchFormat, setPdfDispatchFormat] = useState<'pdf' | 'xlsx' | 'both'>('pdf');
  const [pdfTestOverride, setPdfTestOverride] = useState('8309636226');
  const [pdfTestOnly, setPdfTestOnly] = useState(true);
  const [dispatchingPdf, setDispatchingPdf] = useState(false);
  const [pdfDispatchResult, setPdfDispatchResult] = useState<any>(null);
  const [sendingTestFile, setSendingTestFile] = useState<string | null>(null);

  const fetchGatewayStatus = async () => {
    try {
      setLoadingGateway(true);
      const res = await timetableApi.getWhatsAppStatus();
      const data = res.data || res;
      setGatewayStatus(data);
      if (data.mode) setGatewayMode(data.mode);
    } catch {
      setGatewayStatus({ configured: false, status: 'UNREACHABLE' });
    } finally {
      setLoadingGateway(false);
    }
  };

  useEffect(() => {
    if (activeTab === 'webhooks') {
      fetchGatewayStatus();
      const interval = setInterval(() => {
        fetchGatewayStatus();
      }, 6000);
      return () => clearInterval(interval);
    }
  }, [activeTab]);

  const handleModeChange = async (mode: 'waha' | 'twilio' | 'console') => {
    setGatewayMode(mode);
    try {
      await timetableApi.setWhatsAppMode(mode);
      setToastMessage(`Switched WhatsApp Gateway to ${mode.toUpperCase()} mode.`);
      fetchGatewayStatus();
    } catch (err: any) {
      setToastMessage(`Failed to switch gateway mode: ${err.message}`);
    }
  };

  const handleRestartSession = async () => {
    setRestartingSession(true);
    try {
      await timetableApi.restartWhatsAppSession();
      setToastMessage('WhatsApp session restart requested. Generating new QR...');
      setQrKey(Date.now());
      setTimeout(fetchGatewayStatus, 2500);
    } catch (err: any) {
      setToastMessage(`Error restarting session: ${err.message}`);
    } finally {
      setRestartingSession(false);
    }
  };

  const handleSendTestMessage = async () => {
    if (!testPhone.trim() || testPhone.trim() === '+91') {
      setToastMessage('Please enter a 10-digit mobile number (+91...) for the test message.');
      return;
    }
    setSendingTest(true);
    try {
      await timetableApi.sendTestWhatsApp(testPhone.trim());
      setToastMessage(`Test WhatsApp message dispatched to ${testPhone.trim()}!`);
    } catch (err: any) {
      setToastMessage(`Failed to dispatch test message: ${err.message}`);
    } finally {
      setSendingTest(false);
    }
  };

  const handleSendTestFile = async (fileType: 'pdf' | 'xlsx' | 'image') => {
    const target = (testPhone.trim() && testPhone.trim() !== '+91') ? testPhone.trim() : pdfTestOverride.trim();
    if (!target) {
      setToastMessage('Please enter a target mobile number.');
      return;
    }
    setSendingTestFile(fileType);
    try {
      await timetableApi.sendWhatsAppTestFile(target, fileType);
      setToastMessage(`Dispatched test ${fileType.toUpperCase()} file to ${target} via WhatsApp!`);
    } catch (err: any) {
      setToastMessage(`Failed to send test ${fileType}: ${err?.message || 'Unknown error'}`);
    } finally {
      setSendingTestFile(null);
    }
  };

  const handleDispatchPdf = async () => {
    if (pdfTestOnly && !pdfTestOverride.trim()) {
      setToastMessage('Please enter your mobile number for test dispatch.');
      return;
    }
    setDispatchingPdf(true);
    setPdfDispatchResult(null);
    try {
      const res = await timetableApi.dispatchFacultyTimetablePdf({
        version_id: 5,
        test_phone_override: pdfTestOnly ? pdfTestOverride.trim() : undefined,
        max_faculty: pdfDispatchMode === 'all' ? 2 : 5,
        mode: pdfDispatchMode,
        format: pdfDispatchFormat,
      });
      const data = res.data || res;
      setPdfDispatchResult(data);
      setToastMessage(
        data.mode === 'NEW_TIMETABLE_BROADCAST'
          ? `Dispatched schedule files to ${data.dispatched_count} faculty via WhatsApp!`
          : `Dispatched schedule files to ${data.dispatched_count} modified faculty via WhatsApp!`
      );
    } catch (err: any) {
      setToastMessage(`Dispatch failed: ${err.message || 'Unknown error'}`);
    } finally {
      setDispatchingPdf(false);
    }
  };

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
    disconnect: disconnectTelemetry,
    fetchFallbackSnapshot,
    connectionStatus,
    latencyRttMs,
  } = useTelemetryStore();

  useEffect(() => {
    if (activeTab === 'telemetry') {
      connectTelemetry();
      return () => {
        disconnectTelemetry();
      };
    }
  }, [activeTab, connectTelemetry, disconnectTelemetry]);

  const [telemetry, setTelemetry] = useState<any>(null);
  const [loadingTelemetry, setLoadingTelemetry] = useState(false);

  const fetchTelemetry = async () => {
    setLoadingTelemetry(true);
    try {
      const [res] = await Promise.all([
        timetableApi.getTelemetryMetrics(),
        fetchFallbackSnapshot(),
      ]);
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
            {activeTab === 'telemetry' && (
              <div className="flex items-center gap-2 px-3 py-1.5 bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-mono">
                <span className={`w-2 h-2 rounded-full ${connectionStatus === 'connected' ? 'bg-emerald-500 animate-ping' : 'bg-amber-500'}`} />
                <span className="font-bold text-slate-700 dark:text-slate-200">
                  {connectionStatus === 'connected' ? 'LIVE (1s)' : 'POLLING (2s)'}
                </span>
                <span className="text-slate-400 text-[10px]">RTT: {latencyRttMs}ms</span>
              </div>
            )}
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

      {/* TAB 2: TIMETABLE VERSIONS & ARCHIVE MANAGEMENT */}
      {activeTab === 'versions' && (
        <div className="bg-white dark:bg-slate-900 p-6 rounded-3xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-100 dark:border-slate-800 pb-4">
            <div className="flex items-center gap-3">
              <div className="p-2.5 bg-indigo-50 dark:bg-indigo-950/60 rounded-2xl text-indigo-600 dark:text-indigo-400">
                <Layers className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Timetable Versions &amp; Archive Management</h3>
                <p className="text-xs text-slate-500">Inspect, batch delete, archive to secure backup, and restore timetable versions</p>
              </div>
            </div>

            <div className="flex items-center gap-2 flex-wrap">
              <button
                type="button"
                onClick={handleCreateDummies}
                disabled={creatingDummies}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-indigo-200 dark:border-indigo-800 bg-indigo-50 dark:bg-indigo-950/40 text-indigo-700 dark:text-indigo-300 text-xs font-bold hover:bg-indigo-100 dark:hover:bg-indigo-900/60 transition-all cursor-pointer"
                title="Quickly create 3 dummy versions for testing batch delete and restore"
              >
                <Sparkles className={`w-3.5 h-3.5 ${creatingDummies ? 'animate-spin' : ''}`} />
                <span>+ Create Dummy Versions (3)</span>
              </button>

              <button
                type="button"
                onClick={() => {
                  fetchVersions();
                  fetchArchivedVersions();
                }}
                disabled={loadingVersions || loadingArchived}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-200 text-xs font-bold hover:bg-slate-100 dark:hover:bg-slate-700 transition-all cursor-pointer"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loadingVersions || loadingArchived ? 'animate-spin' : ''}`} />
                <span>Refresh</span>
              </button>
            </div>
          </div>

          {/* Sub-Tab Navigation: Active Versions vs Backup & Recycle Bin */}
          <div className="flex items-center gap-2 border-b border-slate-100 dark:border-slate-800 pb-2">
            <button
              type="button"
              onClick={() => setVersionsSubTab('active')}
              className={`px-3.5 py-1.5 rounded-xl font-extrabold text-xs transition-all flex items-center gap-2 cursor-pointer ${
                versionsSubTab === 'active'
                  ? 'bg-indigo-600 text-white shadow-xs'
                  : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              <span>Active Versions</span>
              <span className={`px-1.5 py-0.2 rounded-full text-[10px] font-mono ${
                versionsSubTab === 'active' ? 'bg-indigo-700 text-white' : 'bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300'
              }`}>
                {versionsList.length}
              </span>
            </button>

            <button
              type="button"
              onClick={() => setVersionsSubTab('archived')}
              className={`px-3.5 py-1.5 rounded-xl font-extrabold text-xs transition-all flex items-center gap-2 cursor-pointer ${
                versionsSubTab === 'archived'
                  ? 'bg-indigo-600 text-white shadow-xs'
                  : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              <Archive className="w-3.5 h-3.5" />
              <span>Backup Storage &amp; Recycle Bin</span>
              <span className={`px-1.5 py-0.2 rounded-full text-[10px] font-mono ${
                versionsSubTab === 'archived' ? 'bg-indigo-700 text-white' : 'bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300'
              }`}>
                {archivedList.length}
              </span>
            </button>
          </div>

          {/* VIEW A: ACTIVE VERSIONS */}
          {versionsSubTab === 'active' && (
            <div className="space-y-4">
              {/* Batch Action Bar (Sticky / Prominent when items selected) */}
              {selectedVersionIds.length > 0 && (
                <div className="p-3.5 rounded-2xl bg-gradient-to-r from-red-50 to-amber-50 dark:from-red-950/40 dark:to-amber-950/40 border border-red-200 dark:border-red-800/80 flex items-center justify-between gap-3 shadow-xs animate-in fade-in">
                  <div className="flex items-center gap-2 text-xs font-bold text-red-900 dark:text-red-200">
                    <CheckSquare className="w-4 h-4 text-red-600 dark:text-red-400" />
                    <span>{selectedVersionIds.length} version(s) selected for deletion</span>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setSelectedVersionIds([])}
                      className="px-3 py-1.5 rounded-xl border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 font-bold text-xs hover:bg-white dark:hover:bg-slate-800 cursor-pointer"
                    >
                      Clear Selection
                    </button>
                    <button
                      type="button"
                      onClick={() => handleOpenDeleteModal()}
                      className="px-4 py-1.5 rounded-xl bg-red-600 hover:bg-red-700 text-white font-black text-xs shadow-xs transition-all flex items-center gap-1.5 cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      <span>Delete Selected ({selectedVersionIds.length})</span>
                    </button>
                  </div>
                </div>
              )}

              {/* Master Select All Row */}
              {versionsList.length > 0 && (
                <div className="flex items-center justify-between px-3 py-2 bg-slate-50/70 dark:bg-slate-800/30 rounded-xl border border-slate-200/60 dark:border-slate-800 text-xs text-slate-600 dark:text-slate-400">
                  <label className="flex items-center gap-2 cursor-pointer font-bold select-none">
                    <input
                      type="checkbox"
                      checked={
                        selectedVersionIds.length > 0 &&
                        selectedVersionIds.length === versionsList.filter((v) => !v.is_active && !v.is_current).length
                      }
                      onChange={(e) => {
                        if (e.target.checked) {
                          // Select all non-active versions
                          const deletable = versionsList
                            .filter((v) => !v.is_active && !v.is_current)
                            .map((v) => v.id);
                          setSelectedVersionIds(deletable);
                        } else {
                          setSelectedVersionIds([]);
                        }
                      }}
                      className="rounded border-slate-300 text-red-600 focus:ring-red-500 w-4 h-4 cursor-pointer"
                    />
                    <span>Select All Deletable Versions</span>
                  </label>
                  <span className="text-[11px] font-semibold text-slate-400">
                    Active production version is protected from deletion
                  </span>
                </div>
              )}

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
                <div className="grid grid-cols-1 gap-2.5">
                  {versionsList.map((ver) => {
                    const isProtected = Boolean(ver.is_active || ver.is_current);
                    const isChecked = selectedVersionIds.includes(ver.id);

                    return (
                      <div
                        key={ver.id}
                        className={`p-4 rounded-2xl border transition-all flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
                          isChecked
                            ? 'bg-red-50/40 dark:bg-red-950/20 border-red-300 dark:border-red-800/80 shadow-2xs'
                            : 'border-slate-200/80 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/40 hover:border-slate-300 dark:hover:border-slate-700'
                        }`}
                      >
                        <div className="flex items-start gap-3">
                          {/* Checkbox */}
                          <div className="pt-0.5">
                            <input
                              type="checkbox"
                              disabled={isProtected}
                              checked={isChecked}
                              onChange={(e) => {
                                if (isProtected) return;
                                if (e.target.checked) {
                                  setSelectedVersionIds([...selectedVersionIds, ver.id]);
                                } else {
                                  setSelectedVersionIds(selectedVersionIds.filter((id) => id !== ver.id));
                                }
                              }}
                              title={isProtected ? 'Active version cannot be deleted' : 'Select for deletion'}
                              className="rounded border-slate-300 text-red-600 focus:ring-red-500 w-4 h-4 cursor-pointer disabled:opacity-30 disabled:cursor-not-allowed"
                            />
                          </div>

                          <div className="space-y-1">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="font-extrabold text-slate-900 dark:text-white text-sm">
                                {ver.version_label || `Version #${ver.id}`}
                              </span>
                              {isProtected && (
                                <span className="px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 font-bold text-[10px] border border-emerald-200 dark:border-emerald-800 flex items-center gap-1">
                                  <Check className="w-2.5 h-2.5" /> Active Version
                                </span>
                              )}
                              <span className="px-2 py-0.5 rounded-full bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300 font-mono text-[10px]">
                                ID #{ver.id}
                              </span>
                              {ver.source && (
                                <span className="px-2 py-0.2 rounded bg-indigo-50 dark:bg-indigo-950/60 text-indigo-600 dark:text-indigo-400 font-mono text-[9px] uppercase border border-indigo-100 dark:border-indigo-900">
                                  {ver.source}
                                </span>
                              )}
                            </div>

                            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
                              <span><strong>Slots:</strong> {ver.slots_count || 0} scheduled</span>
                              <span><strong>Created:</strong> {ver.created_at_ist || ver.effective_date || 'N/A'}</span>
                              {ver.notes && <span className="truncate max-w-md"><strong>Notes:</strong> {ver.notes}</span>}
                            </div>
                          </div>
                        </div>

                        <button
                          type="button"
                          disabled={isProtected}
                          onClick={() => handleOpenDeleteModal([ver])}
                          className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl bg-red-50 dark:bg-red-950/40 hover:bg-red-100 dark:hover:bg-red-900/60 text-red-600 dark:text-red-400 font-bold text-xs border border-red-200 dark:border-red-800 disabled:opacity-30 disabled:cursor-not-allowed transition-all cursor-pointer shrink-0"
                          title={isProtected ? 'Active version cannot be deleted' : 'Archive / Delete this version'}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                          <span>Delete</span>
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* VIEW B: BACKUP STORAGE & RECYCLE BIN */}
          {versionsSubTab === 'archived' && (
            <div className="space-y-4">
              {/* Batch Action Bar for Archived */}
              {selectedArchivedIds.length > 0 && (
                <div className="p-3.5 rounded-2xl bg-gradient-to-r from-emerald-50 via-teal-50 to-red-50 dark:from-emerald-950/40 dark:via-teal-950/40 dark:to-red-950/40 border border-emerald-200 dark:border-emerald-800/80 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-xs animate-in fade-in">
                  <div className="flex items-center gap-2 text-xs font-bold text-emerald-900 dark:text-emerald-200">
                    <CheckSquare className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                    <span>{selectedArchivedIds.length} archived version(s) selected</span>
                  </div>

                  <div className="flex items-center gap-2 flex-wrap">
                    <button
                      type="button"
                      onClick={() => setSelectedArchivedIds([])}
                      className="px-3 py-1.5 rounded-xl border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 font-bold text-xs hover:bg-white dark:hover:bg-slate-800 cursor-pointer"
                    >
                      Clear Selection
                    </button>
                    <button
                      type="button"
                      onClick={handleBatchRestore}
                      className="px-4 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-black text-xs shadow-xs transition-all flex items-center gap-1.5 cursor-pointer"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                      <span>Restore Selected ({selectedArchivedIds.length})</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleOpenPermanentDeleteModal()}
                      className="px-4 py-1.5 rounded-xl bg-red-600 hover:bg-red-700 text-white font-black text-xs shadow-xs transition-all flex items-center gap-1.5 cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      <span>Permanently Delete Selected ({selectedArchivedIds.length})</span>
                    </button>
                  </div>
                </div>
              )}

              {/* Master Select All Row for Archived */}
              {archivedList.length > 0 && (
                <div className="flex items-center justify-between px-3 py-2 bg-slate-50/70 dark:bg-slate-800/30 rounded-xl border border-slate-200/60 dark:border-slate-800 text-xs text-slate-600 dark:text-slate-400">
                  <label className="flex items-center gap-2 cursor-pointer font-bold select-none">
                    <input
                      type="checkbox"
                      checked={
                        selectedArchivedIds.length > 0 &&
                        selectedArchivedIds.length === archivedList.length
                      }
                      onChange={(e) => {
                        if (e.target.checked) {
                          setSelectedArchivedIds(archivedList.map((b) => b.backup_id));
                        } else {
                          setSelectedArchivedIds([]);
                        }
                      }}
                      className="rounded border-slate-300 text-red-600 focus:ring-red-500 w-4 h-4 cursor-pointer"
                    />
                    <span>Select All Archived Backups</span>
                  </label>
                  <span className="text-[11px] font-semibold text-slate-400">
                    {selectedArchivedIds.length} of {archivedList.length} selected
                  </span>
                </div>
              )}

              {loadingArchived ? (
                <div className="py-12 flex flex-col items-center justify-center text-slate-400 text-xs gap-2">
                  <RefreshCw className="w-6 h-6 animate-spin text-emerald-500" />
                  <span>Loading backup storage records...</span>
                </div>
              ) : archivedList.length === 0 ? (
                <div className="py-16 text-center space-y-2 bg-slate-50/50 dark:bg-slate-800/30 rounded-2xl border border-dashed border-slate-200 dark:border-slate-800 p-8">
                  <Archive className="w-10 h-10 text-slate-300 dark:text-slate-600 mx-auto" />
                  <h4 className="font-bold text-sm text-slate-700 dark:text-slate-300">
                    Backup Storage is Empty
                  </h4>
                  <p className="text-xs text-slate-400 max-w-md mx-auto">
                    When versions are deleted, they are securely preserved in the PostgreSQL backup table and will appear here so you can restore them at any time.
                  </p>
                </div>
              ) : (
                <div className="grid grid-cols-1 gap-2.5">
                  {archivedList.map((backup) => {
                    const isChecked = selectedArchivedIds.includes(backup.backup_id);
                    const isRestoring = restoringId === backup.backup_id;

                    return (
                      <div
                        key={`backup-${backup.backup_id}`}
                        className={`p-4 rounded-2xl border transition-all flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
                          isChecked
                            ? 'bg-emerald-50/40 dark:bg-emerald-950/20 border-emerald-300 dark:border-emerald-800/80 shadow-2xs'
                            : 'border-slate-200/80 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/40 hover:border-slate-300 dark:hover:border-slate-700'
                        }`}
                      >
                        <div className="flex items-start gap-3">
                          <div className="pt-0.5">
                            <input
                              type="checkbox"
                              checked={isChecked}
                              onChange={(e) => {
                                if (e.target.checked) {
                                  setSelectedArchivedIds([...selectedArchivedIds, backup.backup_id]);
                                } else {
                                  setSelectedArchivedIds(selectedArchivedIds.filter((id) => id !== backup.backup_id));
                                }
                              }}
                              className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500 w-4 h-4 cursor-pointer"
                            />
                          </div>

                          <div className="space-y-1">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="font-extrabold text-slate-900 dark:text-white text-sm">
                                {backup.version_label}
                              </span>
                              <span className="px-2 py-0.5 rounded-full bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300 font-bold text-[10px] border border-amber-200 dark:border-amber-800">
                                Archived Backup
                              </span>
                              <span className="px-2 py-0.5 rounded-full bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300 font-mono text-[10px]">
                                Orig ID #{backup.original_version_id}
                              </span>
                              <span className="px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 font-bold text-[10px]">
                                {backup.slots_count || 0} Slots Backed Up
                              </span>
                            </div>

                            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
                              <span><strong>Archived On:</strong> {backup.deleted_at_ist || 'N/A'}</span>
                              <span><strong>Archived By:</strong> {backup.deleted_by || 'Coordinator'}</span>
                              {backup.notes && <span className="truncate max-w-md"><strong>Original Notes:</strong> {backup.notes}</span>}
                            </div>
                          </div>
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          <button
                            type="button"
                            disabled={isRestoring}
                            onClick={() => handleRestoreVersion(backup.backup_id, backup.version_label)}
                            className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 hover:bg-emerald-100 dark:hover:bg-emerald-900/60 text-emerald-700 dark:text-emerald-300 font-extrabold text-xs border border-emerald-200 dark:border-emerald-800 shadow-2xs transition-all cursor-pointer"
                          >
                            <RotateCcw className={`w-3.5 h-3.5 ${isRestoring ? 'animate-spin' : ''}`} />
                            <span>{isRestoring ? 'Restoring...' : 'Restore Version'}</span>
                          </button>

                          <button
                            type="button"
                            onClick={() => handleOpenPermanentDeleteModal([backup])}
                            className="p-2 rounded-xl hover:bg-red-50 dark:hover:bg-red-950/40 text-slate-400 hover:text-red-600 dark:hover:text-red-400 transition-all cursor-pointer"
                            title="Permanently Delete (Cannot be undone)"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* MULTI-STEP CONFIRMATION MODAL FOR VERSION DELETION / PERMANENT PURGING */}
      {isDeleteModalOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4 animate-in fade-in">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl max-w-lg w-full p-6 shadow-2xl space-y-5">
            {/* Modal Header */}
            <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800">
              <div className="flex items-center gap-2.5">
                <div className={`p-2 rounded-xl ${
                  deleteActionType === 'permanent'
                    ? 'bg-red-100 dark:bg-red-950/80 text-red-600 dark:text-red-400'
                    : 'bg-amber-50 dark:bg-amber-950/60 text-amber-600 dark:text-amber-400'
                }`}>
                  <AlertTriangle className="w-5 h-5 shrink-0" />
                </div>
                <div>
                  <h3 className="font-extrabold text-base text-slate-900 dark:text-white">
                    {deleteActionType === 'permanent'
                      ? (deleteModalStep === 1 ? 'Step 1: Review Backups to Permanently Purge' : 'Step 2: Authorize Permanent Purge')
                      : (deleteModalStep === 1 ? 'Step 1: Review Selected Versions' : 'Step 2: Authorize Archival Deletion')}
                  </h3>
                  <span className="text-[11px] font-semibold text-slate-400 block">
                    {deleteActionType === 'permanent'
                      ? (deleteModalStep === 1
                          ? `Review the ${versionsToProcess.length} backup record(s) targeted for permanent destruction`
                          : `High-stakes confirmation phrase required to permanently destroy records`)
                      : (deleteModalStep === 1
                          ? `Review the ${versionsToProcess.length} version(s) targeted for deletion`
                          : 'High-stakes authorization phrase required')}
                  </span>
                </div>
              </div>

              <button
                type="button"
                onClick={() => setIsDeleteModalOpen(false)}
                className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* STEP 1: REVIEW SELECTION */}
            {deleteModalStep === 1 && (
              <div className="space-y-4">
                <div className="text-xs text-slate-600 dark:text-slate-300">
                  <p className="font-medium">
                    {deleteActionType === 'permanent' ? (
                      <>You have selected <strong className="text-red-600 dark:text-red-400 font-black">{versionsToProcess.length} backup record(s)</strong> for permanent deletion. Please review the items below:</>
                    ) : (
                      <>You have selected <strong className="text-slate-900 dark:text-white font-black">{versionsToProcess.length} timetable version(s)</strong>. Please review the list below before continuing:</>
                    )}
                  </p>
                </div>

                {/* Selected Versions Scrollable List */}
                <div className="max-h-60 overflow-y-auto space-y-2 pr-1">
                  {versionsToProcess.map((ver, idx) => {
                    const isBackup = Boolean(ver.backup_id);
                    return (
                      <div
                        key={`modal-item-${ver.backup_id || ver.id}-${idx}`}
                        className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700/80 flex items-center justify-between text-xs"
                      >
                        <div className="space-y-0.5">
                          <div className="flex items-center gap-2">
                            <span className="font-extrabold text-slate-900 dark:text-white">
                              {ver.version_label || `Version #${ver.id || ver.backup_id}`}
                            </span>
                            {isBackup ? (
                              <span className="px-1.5 py-0.2 rounded font-mono text-[9px] bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300">
                                Backup #{ver.backup_id} (Orig #{ver.original_version_id})
                              </span>
                            ) : (
                              <span className="px-1.5 py-0.2 rounded font-mono text-[9px] bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300">
                                ID #{ver.id}
                              </span>
                            )}
                          </div>
                          <span className="text-[10px] text-slate-400 block">
                            {isBackup
                              ? `Archived: ${ver.deleted_at_ist || 'N/A'} (by ${ver.deleted_by || 'Coordinator'})`
                              : `Created: ${ver.created_at_ist || ver.effective_date || 'N/A'}`}
                          </span>
                        </div>

                        <span className="px-2 py-0.5 rounded-full bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 font-extrabold text-[10px] border border-indigo-200 dark:border-indigo-800 shrink-0">
                          {ver.slots_count || 0} Slots
                        </span>
                      </div>
                    );
                  })}
                </div>

                {/* Notice Box */}
                {deleteActionType === 'permanent' ? (
                  <div className="p-3.5 rounded-2xl bg-red-50/90 dark:bg-red-950/40 border border-red-300 dark:border-red-800/80 text-red-900 dark:text-red-200 space-y-1">
                    <div className="flex items-center gap-1.5 font-black text-xs text-red-700 dark:text-red-300">
                      <AlertTriangle className="w-4 h-4 text-red-600 dark:text-red-400" />
                      <span>CRITICAL PERMANENT DELETION WARNING</span>
                    </div>
                    <p className="text-[11px] leading-relaxed text-red-700 dark:text-red-300/90 font-medium">
                      These backup records and all their associated slot allocations will be <strong>permanently destroyed</strong> from the PostgreSQL database. This action is <strong>irreversible</strong> and the schedules cannot be restored.
                    </p>
                  </div>
                ) : (
                  <div className="p-3.5 rounded-2xl bg-emerald-50/70 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800/80 text-emerald-900 dark:text-emerald-200 space-y-1">
                    <div className="flex items-center gap-1.5 font-black text-xs text-emerald-800 dark:text-emerald-300">
                      <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                      <span>PostgreSQL Safe Backup Guarantee</span>
                    </div>
                    <p className="text-[11px] leading-relaxed text-emerald-700 dark:text-emerald-300/90 font-medium">
                      These versions are <strong>NOT</strong> permanently destroyed. All slots, section schedules, and faculty mappings will be copied to the <strong>PostgreSQL backup table</strong>. You can restore any version at any time from the <em>Backup Storage &amp; Recycle Bin</em> tab.
                    </p>
                  </div>
                )}

                {/* Modal Footer Step 1 */}
                <div className="flex items-center justify-end gap-2.5 pt-3 border-t border-slate-100 dark:border-slate-800">
                  <button
                    type="button"
                    onClick={() => setIsDeleteModalOpen(false)}
                    className="px-4 py-2 rounded-xl border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 font-bold text-xs hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                  >
                    Cancel
                  </button>

                  <button
                    type="button"
                    onClick={() => setDeleteModalStep(2)}
                    className="px-5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 dark:bg-slate-100 dark:hover:bg-white text-white dark:text-slate-900 font-extrabold text-xs shadow-sm transition-all flex items-center gap-1.5 cursor-pointer"
                  >
                    <span>Continue to Authorization</span>
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            )}

            {/* STEP 2: AUTHORIZATION BY TYPING 'confirm' */}
            {deleteModalStep === 2 && (
              <div className="space-y-4">
                <div className={`p-3.5 rounded-2xl text-xs space-y-1 ${
                  deleteActionType === 'permanent'
                    ? 'bg-red-50 dark:bg-red-950/40 border border-red-300 dark:border-red-800/80 text-red-900 dark:text-red-200'
                    : 'bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800/80 text-amber-900 dark:text-amber-200'
                }`}>
                  <span className="font-extrabold block">
                    {deleteActionType === 'permanent'
                      ? `Authorize Permanent Destruction of ${versionsToProcess.length} Backup Record(s)`
                      : `Confirm Archival of ${versionsToProcess.length} Version(s)`}
                  </span>
                  <p className={`text-[11px] font-medium ${
                    deleteActionType === 'permanent' ? 'text-red-800 dark:text-red-300' : 'text-amber-800 dark:text-amber-300'
                  }`}>
                    To prevent accidental actions, please type <span className="font-mono font-black uppercase text-red-600 dark:text-red-400">confirm</span> in the field below (case-insensitive: &apos;confirm&apos; or &apos;CONFIRM&apos;).
                  </p>
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <label className="font-extrabold text-slate-700 dark:text-slate-300">
                      Type authorization word:
                    </label>
                    {confirmInput.trim().toLowerCase() === 'confirm' ? (
                      <span className="text-emerald-600 dark:text-emerald-400 font-black text-[10px] flex items-center gap-1">
                        <CheckCheck className="w-3.5 h-3.5" /> Authorization Phrase Verified
                      </span>
                    ) : (
                      <span className="text-slate-400 font-medium text-[10px]">
                        Must type: &apos;confirm&apos;
                      </span>
                    )}
                  </div>

                  <input
                    type="text"
                    autoFocus
                    value={confirmInput}
                    onChange={(e) => setConfirmInput(e.target.value)}
                    placeholder="Type 'confirm' here..."
                    className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 font-mono text-sm text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-red-500 shadow-inner"
                  />
                </div>

                {/* Modal Footer Step 2 */}
                <div className="flex items-center justify-between pt-3 border-t border-slate-100 dark:border-slate-800">
                  <button
                    type="button"
                    onClick={() => setDeleteModalStep(1)}
                    className="px-3.5 py-2 rounded-xl border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 font-bold text-xs hover:bg-slate-100 dark:hover:bg-slate-800 transition-all flex items-center gap-1 cursor-pointer"
                  >
                    <ArrowLeft className="w-3.5 h-3.5" />
                    <span>Back to Review</span>
                  </button>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setIsDeleteModalOpen(false)}
                      className="px-4 py-2 rounded-xl border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 font-bold text-xs hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                    >
                      Cancel
                    </button>

                    <button
                      type="button"
                      disabled={confirmInput.trim().toLowerCase() !== 'confirm' || deletingVersions}
                      onClick={handleExecuteBatchDelete}
                      className="px-5 py-2 rounded-xl bg-red-600 hover:bg-red-700 disabled:opacity-40 disabled:cursor-not-allowed text-white font-extrabold text-xs shadow-md transition-all flex items-center gap-1.5 cursor-pointer"
                    >
                      {deletingVersions ? (
                        <>
                          <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                          <span>{deleteActionType === 'permanent' ? 'Permanently Deleting...' : 'Archiving to Backup...'}</span>
                        </>
                      ) : (
                        <>
                          <Trash2 className="w-3.5 h-3.5" />
                          <span>
                            {deleteActionType === 'permanent'
                              ? `Confirm & Permanently Delete ${versionsToProcess.length} Backup(s)`
                              : `Confirm & Archive ${versionsToProcess.length} Version(s)`}
                          </span>
                        </>
                      )}
                    </button>
                  </div>
                </div>
              </div>
            )}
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
            <div className="flex flex-col md:flex-row md:items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-4 gap-3">
              <div className="flex items-center gap-3">
                <div className="p-2.5 bg-emerald-50 dark:bg-emerald-950/60 rounded-2xl text-emerald-600 dark:text-emerald-400">
                  <MessageSquare className="w-5 h-5" />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="font-extrabold text-base text-slate-900 dark:text-white">WhatsApp Emergency Substitute Dispatcher</h3>
                    {gatewayMode === 'waha' && (
                      <span className={`px-2.5 py-0.5 rounded-full font-mono text-[11px] font-bold flex items-center gap-1.5 ${
                        gatewayStatus?.status === 'WORKING'
                          ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20'
                          : gatewayStatus?.status === 'SCAN_QR_CODE'
                          ? 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20'
                          : 'bg-slate-500/10 text-slate-500 border border-slate-500/20'
                      }`}>
                        <span className={`w-1.5 h-1.5 rounded-full ${
                          gatewayStatus?.status === 'WORKING' ? 'bg-emerald-500 animate-pulse' : gatewayStatus?.status === 'SCAN_QR_CODE' ? 'bg-amber-500 animate-ping' : 'bg-slate-400'
                        }`} />
                        {gatewayStatus?.status || (loadingGateway ? 'CHECKING...' : 'STANDBY')}
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500">Autonomous WhatsApp dispatching, interactive two-way smartphone replies, and auto-cascading</p>
                </div>
              </div>

              {/* Mode Switcher Tabs */}
              <div className="flex items-center bg-slate-100 dark:bg-slate-800/80 p-1 rounded-2xl text-xs font-semibold">
                <button
                  type="button"
                  onClick={() => handleModeChange('waha')}
                  className={`px-3 py-1.5 rounded-xl transition-all ${
                    gatewayMode === 'waha'
                      ? 'bg-white dark:bg-slate-900 text-indigo-600 dark:text-indigo-400 shadow-xs font-bold'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
                  }`}
                >
                  WAHA (Free Docker)
                </button>
                <button
                  type="button"
                  onClick={() => handleModeChange('console')}
                  className={`px-3 py-1.5 rounded-xl transition-all ${
                    gatewayMode === 'console'
                      ? 'bg-white dark:bg-slate-900 text-indigo-600 dark:text-indigo-400 shadow-xs font-bold'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
                  }`}
                >
                  Console Sim
                </button>
                <button
                  type="button"
                  onClick={() => handleModeChange('twilio')}
                  className={`px-3 py-1.5 rounded-xl transition-all ${
                    gatewayMode === 'twilio'
                      ? 'bg-white dark:bg-slate-900 text-indigo-600 dark:text-indigo-400 shadow-xs font-bold'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
                  }`}
                >
                  Twilio API
                </button>
              </div>
            </div>

            {/* WAHA SELF-HOSTED GATEWAY PANEL */}
            {gatewayMode === 'waha' && (
              <div className="space-y-6">
                {gatewayStatus?.status === 'WORKING' ? (
                  /* Connected State Card */
                  <div className="p-5 rounded-2xl bg-emerald-50/60 dark:bg-emerald-950/20 border border-emerald-500/30 flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
                    <div className="flex items-center gap-3.5">
                      <div className="p-3 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 rounded-2xl shrink-0">
                        <CheckCircle2 className="w-6 h-6" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">Department Gateway Connected</h4>
                          <span className="px-2 py-0.5 rounded-md bg-emerald-500/20 text-emerald-600 dark:text-emerald-400 text-[10px] font-mono font-bold">
                            ONLINE
                          </span>
                        </div>
                        <p className="text-xs text-slate-600 dark:text-slate-300 font-mono mt-0.5">
                          Linked Phone: +{gatewayStatus.phone || '91XXXXXXXXXX'} {gatewayStatus.push_name ? `(${gatewayStatus.push_name})` : ''}
                        </p>
                        <p className="text-[11px] text-slate-400 mt-0.5">
                          Engine: {gatewayStatus.engine || 'WEBJS'} • Zero per-message API fees • Unlimited two-way dispatching
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2.5 w-full md:w-auto justify-end">
                      <button
                        type="button"
                        onClick={handleRestartSession}
                        disabled={restartingSession}
                        className="px-3.5 py-2 rounded-xl text-xs font-bold text-slate-700 dark:text-slate-300 bg-slate-200/70 dark:bg-slate-800 hover:bg-slate-300 transition-colors"
                      >
                        {restartingSession ? 'Restarting...' : 'Unlink / Re-pair'}
                      </button>
                    </div>
                  </div>
                ) : (
                  /* QR Code Pairing Card */
                  <div className="p-6 rounded-2xl bg-slate-50 dark:bg-slate-800/40 border border-slate-200/80 dark:border-slate-800 space-y-4">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2.5">
                        <QrCode className="w-5 h-5 text-indigo-600 dark:text-indigo-400" />
                        <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">Pair Department WhatsApp Account</h4>
                      </div>
                      <button
                        type="button"
                        onClick={() => { setQrKey(Date.now()); fetchGatewayStatus(); }}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold text-indigo-600 dark:text-indigo-400 hover:bg-indigo-50 dark:hover:bg-indigo-950/40 transition-colors"
                      >
                        <RefreshCw className="w-3.5 h-3.5" />
                        Refresh QR
                      </button>
                    </div>

                    <div className="flex flex-col md:flex-row items-center gap-8 justify-center py-2">
                      <div className="p-3 bg-white rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700">
                        <img
                          src={`/api/v1/agent/whatsapp/qr?t=${qrKey}`}
                          alt="WhatsApp Pairing QR Code"
                          className="w-48 h-48 object-contain"
                          onError={(e) => {
                            // Fallback placeholder if container is starting up
                            (e.target as HTMLImageElement).src = 'data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="0 0 200 200"><rect width="200" height="200" fill="%23f1f5f9"/><text x="50%" y="50%" dominant-baseline="middle" text-anchor="middle" font-family="sans-serif" font-size="12" fill="%2364748b">Loading QR Stream...</text></svg>';
                          }}
                        />
                      </div>

                      <div className="space-y-3 max-w-sm text-xs text-slate-600 dark:text-slate-300">
                        <div className="flex items-start gap-2.5">
                          <span className="flex items-center justify-center w-5 h-5 rounded-full bg-indigo-600 text-white font-bold text-[10px] shrink-0 mt-0.5">1</span>
                          <p>Open <b>WhatsApp</b> on the designated department smartphone.</p>
                        </div>
                        <div className="flex items-start gap-2.5">
                          <span className="flex items-center justify-center w-5 h-5 rounded-full bg-indigo-600 text-white font-bold text-[10px] shrink-0 mt-0.5">2</span>
                          <p>Go to <b>Settings</b> or <b>⋮ (Menu)</b> and tap <b>Linked Devices</b>.</p>
                        </div>
                        <div className="flex items-start gap-2.5">
                          <span className="flex items-center justify-center w-5 h-5 rounded-full bg-indigo-600 text-white font-bold text-[10px] shrink-0 mt-0.5">3</span>
                          <p>Tap <b>Link a Device</b> and point your phone at this screen.</p>
                        </div>
                        <p className="text-[11px] text-slate-400 pt-1">
                          * Session tokens are persisted securely in <code>waha_sessions/</code> and automatically restore across server reboots.
                        </p>
                      </div>
                    </div>
                  </div>
                )}

                {/* Test Dispatch Sub-Bar */}
                <div className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/40 border border-slate-200/80 dark:border-slate-800 flex flex-col gap-3 text-xs">
                  <div className="flex flex-col sm:flex-row items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5 w-full sm:w-auto">
                      <Smartphone className="w-4 h-4 text-slate-500" />
                      <span className="font-bold text-slate-700 dark:text-slate-300 whitespace-nowrap">Test Phone:</span>
                      <input
                        type="text"
                        placeholder="8309636226"
                        value={testPhone}
                        onChange={e => setTestPhone(e.target.value)}
                        className="px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 font-mono text-slate-900 dark:text-white w-44"
                      />
                    </div>
                    <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto">
                      <button
                        type="button"
                        onClick={handleSendTestMessage}
                        disabled={sendingTest}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white font-bold transition-all shadow-xs text-xs"
                      >
                        <Send className="w-3.5 h-3.5" />
                        {sendingTest ? 'Sending...' : 'Send Text'}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSendTestFile('pdf')}
                        disabled={!!sendingTestFile}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-red-600 hover:bg-red-700 text-white font-bold transition-all shadow-xs text-xs"
                      >
                        <FileText className="w-3.5 h-3.5" />
                        {sendingTestFile === 'pdf' ? 'Sending...' : 'Test PDF'}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSendTestFile('xlsx')}
                        disabled={!!sendingTestFile}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold transition-all shadow-xs text-xs"
                      >
                        <FileText className="w-3.5 h-3.5" />
                        {sendingTestFile === 'xlsx' ? 'Sending...' : 'Test Excel (.xlsx)'}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSendTestFile('image')}
                        disabled={!!sendingTestFile}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-purple-600 hover:bg-purple-700 text-white font-bold transition-all shadow-xs text-xs"
                      >
                        <FileText className="w-3.5 h-3.5" />
                        {sendingTestFile === 'image' ? 'Sending...' : 'Test Image (.png)'}
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* CONSOLE SIMULATION PANEL */}
            {gatewayMode === 'console' && (
              <div className="p-4 rounded-2xl bg-indigo-50/60 dark:bg-indigo-950/20 border border-indigo-500/20 text-xs text-slate-700 dark:text-slate-300 space-y-1.5">
                <div className="flex items-center gap-2 font-bold text-indigo-700 dark:text-indigo-300">
                  <CheckCircle2 className="w-4 h-4" />
                  <span>In-Memory Console Simulation Active</span>
                </div>
                <p>
                  All emergency substitute notifications and confirmations execute with sub-millisecond in-memory dispatch. Ideal for unit tests, offline demos, and staging environments without live mobile network connections.
                </p>
              </div>
            )}

            {/* TWILIO CLOUD PANEL */}
            {gatewayMode === 'twilio' && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-5 text-xs">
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
              </div>
            )}

            {/* Auto-Cascade Timeout Configuration */}
            <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex flex-col md:flex-row items-center justify-between gap-4 text-xs">
              <div className="flex items-center gap-3">
                <Clock className="w-4 h-4 text-slate-500" />
                <div>
                  <label className="font-bold text-slate-700 dark:text-slate-300">Auto-Cascade Response Timeout</label>
                  <p className="text-[11px] text-slate-400">If substitute faculty does not respond within this window, the system automatically dispatches to candidate #2</p>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <input
                  type="number"
                  min={2}
                  max={60}
                  value={whatsapp.auto_cascade_timeout_mins}
                  onChange={e => setWhatsapp({ ...whatsapp, auto_cascade_timeout_mins: Number(e.target.value) })}
                  className="w-20 px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold text-center"
                />
                <span className="font-bold text-slate-500">Mins</span>
              </div>
            </div>

            {/* Targeted Faculty Timetable PDF Dispatch Card */}
            <div className="pt-4 border-t border-slate-100 dark:border-slate-800 space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <div className="p-2 bg-indigo-50 dark:bg-indigo-950/60 rounded-xl text-indigo-600 dark:text-indigo-400">
                    <FileText className="w-4 h-4" />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-slate-800 dark:text-slate-200 text-xs">Targeted Timetable PDF Dispatch</span>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-indigo-100 text-indigo-700 dark:bg-indigo-900/50 dark:text-indigo-300">Agent 10 • PDF Engine</span>
                    </div>
                    <p className="text-[11px] text-slate-400">Generate and dispatch personalized A4 schedule PDFs directly to faculty via WhatsApp.</p>
                  </div>
                </div>
              </div>

              <div className="bg-slate-50 dark:bg-slate-800/60 p-4 rounded-2xl border border-slate-100 dark:border-slate-800 space-y-3">
                <div className="flex flex-col md:flex-row gap-4 items-start md:items-center justify-between">
                  <div className="flex items-center gap-4 text-xs font-semibold">
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="radio"
                        name="dispatch_mode"
                        checked={pdfDispatchMode === 'modified'}
                        onChange={() => setPdfDispatchMode('modified')}
                        className="text-indigo-600 focus:ring-indigo-500"
                      />
                      <span>Modified Faculty Only (Differential)</span>
                    </label>
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="radio"
                        name="dispatch_mode"
                        checked={pdfDispatchMode === 'all'}
                        onChange={() => setPdfDispatchMode('all')}
                        className="text-indigo-600 focus:ring-indigo-500"
                      />
                      <span>All Scheduled Faculty (New Release)</span>
                    </label>
                  </div>

                  <label className="flex items-center gap-2 text-xs font-bold text-amber-600 dark:text-amber-400 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={pdfTestOnly}
                      onChange={e => setPdfTestOnly(e.target.checked)}
                      className="rounded border-amber-400 text-amber-600 focus:ring-amber-500"
                    />
                    <span>Test Mode (Route only to my phone)</span>
                  </label>
                </div>

                {pdfTestOnly && (
                  <div className="flex flex-col sm:flex-row items-center gap-2 pt-2">
                    <span className="text-xs text-slate-500 font-semibold shrink-0">Test Phone:</span>
                    <input
                      type="text"
                      value={pdfTestOverride}
                      onChange={e => setPdfTestOverride(e.target.value)}
                      placeholder="e.g. 8309636226"
                      className="w-full sm:w-64 px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-white font-mono text-xs font-bold"
                    />
                    <span className="text-[11px] text-slate-400">All faculty schedules will be sent only to this number with faculty header tags.</span>
                  </div>
                )}

                {/* Schedule Format Selection */}
                <div className="flex flex-wrap items-center gap-4 text-xs font-semibold pt-2 border-t border-slate-200/50 dark:border-slate-700/50">
                  <span className="text-slate-500 font-bold shrink-0">File Format:</span>
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      name="dispatch_format"
                      checked={pdfDispatchFormat === 'pdf'}
                      onChange={() => setPdfDispatchFormat('pdf')}
                      className="text-indigo-600 focus:ring-indigo-500"
                    />
                    <span>📄 PDF (.pdf)</span>
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      name="dispatch_format"
                      checked={pdfDispatchFormat === 'xlsx'}
                      onChange={() => setPdfDispatchFormat('xlsx')}
                      className="text-indigo-600 focus:ring-indigo-500"
                    />
                    <span>📊 Excel (.xlsx)</span>
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      name="dispatch_format"
                      checked={pdfDispatchFormat === 'both'}
                      onChange={() => setPdfDispatchFormat('both')}
                      className="text-indigo-600 focus:ring-indigo-500"
                    />
                    <span>📦 Both (PDF & Excel)</span>
                  </label>
                </div>

                <div className="flex items-center justify-between pt-2">
                  <p className="text-[11px] text-slate-500">
                    {pdfDispatchMode === 'modified'
                      ? 'Diff engine checks slot relocations and sends revised schedules only to affected instructors.'
                      : 'Initial timetable publish: Generates and dispatches schedules for all teaching faculty.'}
                  </p>
                  <button
                    type="button"
                    onClick={handleDispatchPdf}
                    disabled={dispatchingPdf}
                    className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white font-bold text-xs shadow-xs flex items-center gap-2 shrink-0 disabled:opacity-50"
                  >
                    {dispatchingPdf ? (
                      <>
                        <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                        <span>Generating & Dispatching...</span>
                      </>
                    ) : (
                      <>
                        <FileText className="w-3.5 h-3.5" />
                        <span>Dispatch Schedules ({pdfDispatchFormat.toUpperCase()})</span>
                      </>
                    )}
                  </button>
                </div>

                {pdfDispatchResult && (
                  <div className="p-3 bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-700 text-xs space-y-1">
                    <div className="flex items-center justify-between font-bold text-slate-800 dark:text-slate-200">
                      <span>Status: {pdfDispatchResult.status} ({pdfDispatchResult.mode})</span>
                      <span className="text-emerald-600 dark:text-emerald-400">{pdfDispatchResult.dispatched_count} PDF(s) Dispatched</span>
                    </div>
                    {pdfDispatchResult.dispatches?.map((d: any, idx: number) => (
                      <div key={idx} className="text-[11px] text-slate-500 font-mono">
                        ✓ {d.faculty} → {d.target_phone} (msg_id: {d.message_id || 'simulated'})
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div className="flex justify-end pt-2">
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
          {(() => {
            const sys = liveTelemetry?.system;
            const db = liveTelemetry?.database;
            const red = liveTelemetry?.redis;
            const iot = liveTelemetry?.iot_smartclass;
            const sol = liveTelemetry?.solver;
            const agt = liveTelemetry?.agent_society;

            return (
              <>
                <LiveSystemStreamChart
                  data={rollingHistory}
                  currentCpu={sys?.cpu_percent ?? 0}
                  currentMem={sys?.memory_rss_mb ?? 0}
                />
                <ContainerFleetGrid containers={sys?.containers ?? []} />
                <EnvironmentalGauges
                  co2Ppm={iot?.avg_room_co2_ppm ?? null}
                  tempC={iot?.avg_room_temp_c ?? null}
                  noiseDb={iot?.avg_noise_db ?? null}
                  hvacPowerKw={iot?.active_hvac_power_kw ?? null}
                  dbPoolActive={db?.pool_active ?? null}
                  dbPoolSize={db?.pool_size ?? null}
                  redisP99Ms={red?.p99_latency_ms ?? null}
                />
                <IoTRoomGrid
                  rooms={iot?.rooms_live ?? []}
                  ghostAlerts={iot?.ghost_alerts ?? []}
                  monitoredCount={iot?.monitored_rooms_count ?? db?.table_counts?.rooms ?? 0}
                  activeCount={iot?.active_occupied_rooms ?? 0}
                />
                <SolverAgentLivePanel
                  solverData={sol ?? null}
                  agentData={agt ?? null}
                />
              </>
            );
          })()}
        </div>
      )}
    </div>
  );
}
