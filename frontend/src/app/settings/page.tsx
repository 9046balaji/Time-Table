'use client';

import React, { useState, useEffect } from 'react';
import {
  User,
  Shield,
  CheckCircle2,
  Save,
  Clock,
  Activity,
  Layers,
  RefreshCw,
  Check,
  Bell,
  MessageSquare,
  FileText,
  Sparkles,
  Trash2,
  X,
  AlertTriangle,
  QrCode,
  Smartphone,
  Send,
  RotateCcw,
  CheckSquare,
  Archive,
  ChevronRight,
  ArrowLeft,
  History,
  ShieldCheck,
  CheckCheck,
  Search,
  ArrowDownUp,
} from 'lucide-react';
import { getApiBaseUrl, timetableApi } from '@/lib/api';
import { authenticatedFetch, fetchCurrentUser } from '@/lib/auth';
import { PlatformWahaSessionGate } from '@/components/settings/PlatformWahaSessionGate';
import { UserManagementPanel } from '@/components/settings/UserManagementPanel';
import { ChangePasswordCard } from '@/components/settings/ChangePasswordCard';
import { describeWhatsAppTestOutcome } from '@/lib/whatsappTestOutcome';
import { useTelemetryStore } from '@/lib/telemetryStore';
import { LiveSystemStreamChart } from '@/components/telemetry/LiveSystemStreamChart';
import { ContainerFleetGrid } from '@/components/telemetry/ContainerFleetGrid';
import { EnvironmentalGauges } from '@/components/telemetry/EnvironmentalGauges';
import { SolverAgentLivePanel } from '@/components/telemetry/SolverAgentLivePanel';
import { getSavedState, saveState, getActiveVersion, saveActiveVersion } from '@/lib/persistence';
import { toast } from '@/hooks/useToast';
import type {
  CutoverReadinessReport,
  SystemSettingsHistoryResponse,
  TimetableVersionInfo,
} from '@/lib/types';

type SettingsTab = 'profile' | 'users' | 'versions' | 'webhooks' | 'telemetry';
type ArchivedVersionRecord = {
  backup_id: number;
  original_version_id: number;
  version_label: string;
  source?: string;
  notes?: string;
  slots_count?: number;
  deleted_at?: string | null;
  deleted_at_ist?: string;
  deleted_by?: string;
};

export default function SettingsPage() {
  const [activeTab, setActiveTabState] = useState<SettingsTab>('profile');

  useEffect(() => {
    setActiveTabState(getSavedState<SettingsTab>('vfstr_settings_tab', 'tab', 'profile'));
  }, []);
  const setActiveTab = (tab: SettingsTab) => {
    setActiveTabState(tab);
    saveState('vfstr_settings_tab', tab, 'tab');
  };
  const [saving, setSaving] = useState(false);
  const [settingsLoaded, setSettingsLoaded] = useState(false);
  const [settingsLoadError, setSettingsLoadError] = useState<string | null>(null);
  const [settingsLoadKey, setSettingsLoadKey] = useState(0);
  const [savedSettingsSnapshot, setSavedSettingsSnapshot] = useState<string | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [isInstitutionAdmin, setIsInstitutionAdmin] = useState(false);
  const [isPlatformAdmin, setIsPlatformAdmin] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void fetchCurrentUser(getApiBaseUrl())
      .then((result) => {
        if (cancelled) return;
        const role = String(result.data?.role || '').toUpperCase();
        const admin = result.ok && ['ADMIN', 'INSTITUTION_ADMIN', 'SUPER_ADMIN'].includes(role);
        setIsInstitutionAdmin(admin);
        setIsPlatformAdmin(result.ok && role === 'SUPER_ADMIN');
        if (!admin) {
          setActiveTabState((prev) =>
            prev === 'users' || prev === 'webhooks' || prev === 'telemetry' ? 'profile' : prev
          );
        }
        setAuthChecked(true);
      })
      .catch(() => {
        if (!cancelled) {
          setIsInstitutionAdmin(false);
          setIsPlatformAdmin(false);
          setAuthChecked(true);
        }
      });
    return () => { cancelled = true; };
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

  const [, setTelemetry] = useState<any>(null);
  const [cutoverReadiness, setCutoverReadiness] = useState<CutoverReadinessReport | null>(null);
  const [, setTelemetryError] = useState<string | null>(null);
  const [, setCutoverReadinessError] = useState<string | null>(null);
  const [loadingTelemetry, setLoadingTelemetry] = useState(false);

  const fetchTelemetry = async () => {
    setLoadingTelemetry(true);
    setTelemetryError(null);
    setCutoverReadinessError(null);
    const [telResult, cutoverResult] = await Promise.allSettled([
      timetableApi.getTelemetryMetrics(),
      timetableApi.getCutoverReadiness(),
      fetchFallbackSnapshot(),
    ]);
    if (telResult.status === 'fulfilled') {
      setTelemetry(telResult.value.data);
    } else {
      setTelemetry(null);
      setTelemetryError(telResult.reason instanceof Error ? telResult.reason.message : 'Unable to load telemetry metrics.');
    }
    if (cutoverResult.status === 'fulfilled') {
      setCutoverReadiness(cutoverResult.value?.data ?? null);
    } else {
      setCutoverReadiness(null);
      setCutoverReadinessError(cutoverResult.reason instanceof Error ? cutoverResult.reason.message : 'Unable to load cutover readiness.');
    }
    setLoadingTelemetry(false);
  };

  useEffect(() => {
    if (activeTab === 'telemetry') {
      void fetchTelemetry();
    }
  }, [activeTab]);

  // Timetable Versions Deletion & Archival State
  const [versionsSubTab, setVersionsSubTab] = useState<'active' | 'archived'>('active');
  const [versionsList, setVersionsList] = useState<(TimetableVersionInfo & { source?: string })[]>([]);
  const [archivedList, setArchivedList] = useState<ArchivedVersionRecord[]>([]);
  const [loadingVersions, setLoadingVersions] = useState(false);
  const [loadingArchived, setLoadingArchived] = useState(false);
  const [versionSearch, setVersionSearch] = useState('');
  const [versionFilter, setVersionFilter] = useState<'all' | 'protected' | 'deletable'>('all');
  const [versionSort, setVersionSort] = useState<'newest' | 'oldest' | 'most-slots' | 'fewest-slots'>('newest');
  const [archivedSearch, setArchivedSearch] = useState('');
  const [archivedSort, setArchivedSort] = useState<'newest' | 'oldest' | 'most-slots' | 'fewest-slots'>('newest');

  const visibleVersions = versionsList
    .filter((version) => {
      const isProtected = Boolean(version.is_active || version.is_current);
      const matchesFilter = versionFilter === 'all'
        || (versionFilter === 'protected' && isProtected)
        || (versionFilter === 'deletable' && !isProtected);
      const searchText = [version.version_label, version.notes, version.id, version.effective_date]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return matchesFilter && searchText.includes(versionSearch.trim().toLowerCase());
    })
    .sort((a, b) => {
      if (versionSort === 'most-slots') return (b.slots_count ?? 0) - (a.slots_count ?? 0);
      if (versionSort === 'fewest-slots') return (a.slots_count ?? 0) - (b.slots_count ?? 0);
      const aCreated = Date.parse(a.created_at ?? '');
      const bCreated = Date.parse(b.created_at ?? '');
      const dateOrder = Number.isNaN(aCreated) || Number.isNaN(bCreated) ? b.id - a.id : bCreated - aCreated;
      return versionSort === 'newest' ? dateOrder : -dateOrder;
    });
  const deletableVisibleVersions = visibleVersions.filter((version) => !version.is_active && !version.is_current);
  const visibleArchivedList = archivedList
    .filter((backup) => {
      const searchText = [
        backup.version_label,
        backup.backup_id,
        backup.original_version_id,
        backup.source,
        backup.notes,
        backup.deleted_by,
        backup.deleted_at_ist,
      ].filter(Boolean).join(' ').toLowerCase();
      return searchText.includes(archivedSearch.trim().toLowerCase());
    })
    .sort((a, b) => {
      if (archivedSort === 'most-slots') return (b.slots_count ?? 0) - (a.slots_count ?? 0);
      if (archivedSort === 'fewest-slots') return (a.slots_count ?? 0) - (b.slots_count ?? 0);
      const aDeleted = Date.parse(a.deleted_at ?? '');
      const bDeleted = Date.parse(b.deleted_at ?? '');
      const dateOrder = Number.isNaN(aDeleted) || Number.isNaN(bDeleted)
        ? b.backup_id - a.backup_id
        : bDeleted - aDeleted;
      return archivedSort === 'newest' ? dateOrder : -dateOrder;
    });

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
  const [publishingId, setPublishingId] = useState<number | null>(null);
  const [creatingDummies, setCreatingDummies] = useState(false);

  const fetchVersions = async () => {
    setLoadingVersions(true);
    try {
      const res = await timetableApi.getVersions();
      const list = Array.isArray(res.data) ? res.data : (Array.isArray(res) ? res : []);
      setVersionsList(list);
    } catch (err: any) {
      setVersionsList([]);
      toast.error('Versions Unavailable', err?.response?.data?.detail || err?.message || 'Unable to load timetable versions.');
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
    } catch (err: any) {
      setArchivedList([]);
      toast.error('Archived Versions Unavailable', err?.response?.data?.detail || err?.message || 'Unable to load archived timetable versions.');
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
        toast.success('Archived Versions', `Successfully moved ${ids.length} version(s) to secure backup storage!`);
        setSelectedVersionIds([]);
      } else {
        const backupIds = versionsToProcess.map((b) => b.backup_id);
        await timetableApi.batchPermanentlyDeleteArchived(backupIds);
        toast.success('Versions Purged', `Permanently purged ${backupIds.length} backup record(s) from database!`);
        setSelectedArchivedIds([]);
      }
      setIsDeleteModalOpen(false);
      setVersionsToProcess([]);
      setConfirmInput('');
      fetchVersions();
      fetchArchivedVersions();
    } catch (err: any) {
      toast.error('Operation Failed', `Failed to ${deleteActionType === 'archive' ? 'archive' : 'permanently purge'}: ${err?.response?.data?.detail || err?.message || 'Unknown error'}`);
    } finally {
      setDeletingVersions(false);
    }
  };

  const handleRestoreVersion = async (backupId: number, versionLabel: string) => {
    setRestoringId(backupId);
    try {
      await timetableApi.restoreVersion(backupId);
      toast.success('Version Restored', `Version '${versionLabel}' successfully restored from backup!`);
      fetchVersions();
      fetchArchivedVersions();
    } catch (err: any) {
      toast.error('Restore Failed', `Failed to restore version: ${err?.response?.data?.detail || err?.message || 'Unknown error'}`);
    } finally {
      setRestoringId(null);
    }
  };

  const handleBatchRestore = async () => {
    if (selectedArchivedIds.length === 0) return;
    try {
      await timetableApi.batchRestoreVersions(selectedArchivedIds);
      toast.success('Batch Restore Complete', `Successfully restored ${selectedArchivedIds.length} version(s) from backup storage!`);
      setSelectedArchivedIds([]);
      fetchVersions();
      fetchArchivedVersions();
    } catch (err: any) {
      toast.error('Batch Restore Failed', `Failed to batch restore: ${err?.response?.data?.detail || err?.message || 'Unknown error'}`);
    }
  };

  const handlePublishVersion = async (versionId: number, label: string) => {
    setPublishingId(versionId);
    try {
      await timetableApi.publishVersion(versionId);
      saveActiveVersion(versionId, 'version_id', label);
      toast.success('Version Published', `Version '${label}' is now the active timetable.`);
      fetchVersions();
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      const msg = typeof detail === 'string' ? detail : err?.message || 'Unknown error';
      toast.error('Publish Blocked', msg);
    } finally {
      setPublishingId(null);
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
      toast.success('Test Versions Created', `Created 3 dummy test versions for batch testing!`);
      fetchVersions();
    } catch (err: any) {
      toast.error('Creation Failed', `Failed to create dummy versions: ${err?.response?.data?.detail || err?.message || 'Unknown error'}`);
    } finally {
      setCreatingDummies(false);
    }
  };

  // Profile Form State
  const [profile, setProfile] = useState({
    name: '',
    employee_id: '',
    designation: '',
    department: '',
    email: '',
    phone: '',
    office_location: '',
  });
  const [settingsHistory, setSettingsHistory] = useState<SystemSettingsHistoryResponse | null>(null);
  const [settingsHistoryLoading, setSettingsHistoryLoading] = useState(false);
  const [settingsHistoryError, setSettingsHistoryError] = useState<string | null>(null);
  const [rollbackTarget, setRollbackTarget] = useState<number | null>(null);
  const [rollbackReason, setRollbackReason] = useState('');
  const [rollingBack, setRollingBack] = useState(false);

  const fetchSettingsHistory = async () => {
    setSettingsHistoryLoading(true);
    try {
      const response = await timetableApi.getSettingsHistory();
      setSettingsHistory(response.data);
      setSettingsHistoryError(null);
    } catch {
      setSettingsHistory(null);
      setSettingsHistoryError('Revision history is unavailable. Apply the settings history migration and retry.');
    } finally {
      setSettingsHistoryLoading(false);
    }
  };

  const settingsSnapshot = JSON.stringify(profile);
  const hasUnsavedSettings = settingsLoaded
    && savedSettingsSnapshot !== null
    && settingsSnapshot !== savedSettingsSnapshot;

  useEffect(() => {
    if (settingsLoaded && savedSettingsSnapshot === null) {
      setSavedSettingsSnapshot(settingsSnapshot);
    }
  }, [settingsLoaded, savedSettingsSnapshot, settingsSnapshot]);

  useEffect(() => {
    if (!hasUnsavedSettings) return;
    const warnBeforeLeaving = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', warnBeforeLeaving);
    return () => window.removeEventListener('beforeunload', warnBeforeLeaving);
  }, [hasUnsavedSettings]);

  // WhatsApp Gateway State (WAHA / Console)
  const [gatewayMode, setGatewayMode] = useState<'waha' | 'console'>('waha');
  const [gatewayStatus, setGatewayStatus] = useState<any>(null);
  const [loadingGateway, setLoadingGateway] = useState(false);
  const [qrKey, setQrKey] = useState<number>(() => Date.now());
  const [qrImageUrl, setQrImageUrl] = useState<string | null>(null);
  const [qrLoadError, setQrLoadError] = useState<string | null>(null);
  const [testPhone, setTestPhone] = useState('+91');
  const [sendingTest, setSendingTest] = useState(false);
  const [restartingSession, setRestartingSession] = useState(false);

  // Timetable Schedule Dispatch State
  const [pdfDispatchMode, setPdfDispatchMode] = useState<'modified' | 'all'>('modified');
  const [pdfDispatchFormat, setPdfDispatchFormat] = useState<'pdf' | 'xlsx' | 'both'>('pdf');
  const [pdfTestOverride, setPdfTestOverride] = useState('');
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
      void fetchCurrentUser(getApiBaseUrl())
        .then((result) => {
          if (!result.ok || !result.data) throw new Error('Could not verify platform role');
          setIsPlatformAdmin(String(result.data?.role || '').toUpperCase() === 'SUPER_ADMIN');
        })
        .catch(() => setIsPlatformAdmin(false));
      fetchGatewayStatus();
      const interval = setInterval(() => {
        fetchGatewayStatus();
      }, 6000);
      return () => clearInterval(interval);
    }
  }, [activeTab]);

  const handleModeChange = async (mode: 'waha' | 'console') => {
    try {
      const res = await timetableApi.setWhatsAppMode(mode);
      const data = res.data || res;
      setGatewayMode(data.mode || mode);
      toast.success('Gateway Mode Updated', `Switched WhatsApp Gateway to ${mode.toUpperCase()} mode.`);
      fetchGatewayStatus();
    } catch (err: any) {
      toast.error('Gateway Error', `Failed to switch gateway mode: ${err.message || 'Unknown error'}`);
      fetchGatewayStatus();
    }
  };

  const handleRestartSession = async () => {
    setRestartingSession(true);
    try {
      await timetableApi.restartWhatsAppSession();
      toast.info('Session Restart Requested', 'WhatsApp session restart requested. Generating new QR...');
      setQrKey(Date.now());
      setTimeout(fetchGatewayStatus, 2500);
    } catch (err: any) {
      toast.error('Session Restart Failed', `Error restarting session: ${err.message || 'Unknown error'}`);
    } finally {
      setRestartingSession(false);
    }
  };

  useEffect(() => {
    if (activeTab !== 'webhooks' || gatewayMode !== 'waha' || gatewayStatus?.status === 'WORKING' || !isPlatformAdmin) {
      setQrImageUrl(null);
      setQrLoadError(null);
      return;
    }
    const controller = new AbortController();
    let objectUrl: string | null = null;
    setQrLoadError(null);
    void authenticatedFetch(`/api/v1/agent/whatsapp/qr?t=${qrKey}`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error(`QR request failed (${response.status})`);
        const blob = await response.blob();
        if (!blob.type.startsWith('image/')) throw new Error('QR response was not an image');
        objectUrl = URL.createObjectURL(blob);
        setQrImageUrl(objectUrl);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setQrLoadError(error instanceof Error ? error.message : 'QR code could not be loaded');
      });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [activeTab, gatewayMode, gatewayStatus?.status, qrKey, isPlatformAdmin]);

  const handleSendTestMessage = async () => {
    if (!testPhone.trim() || testPhone.trim() === '+91') {
      toast.warning('Input Required', 'Please enter a 10-digit mobile number (+91...) for the test message.');
      return;
    }
    setSendingTest(true);
    try {
      const response = await timetableApi.sendTestWhatsApp(testPhone.trim());
      const data = response.data || response;
      const outcome = describeWhatsAppTestOutcome(data.status, 'text', testPhone.trim(), data.message);
      toast[outcome.kind](outcome.title, outcome.message);
    } catch (err: any) {
      toast.error('Dispatch Failed', `Failed to dispatch test message: ${err.message || 'Unknown error'}`);
    } finally {
      setSendingTest(false);
    }
  };

  const handleSendTestFile = async (fileType: 'pdf' | 'xlsx' | 'image') => {
    const target = (testPhone.trim() && testPhone.trim() !== '+91') ? testPhone.trim() : pdfTestOverride.trim();
    if (!target) {
      toast.warning('Input Required', 'Please enter a target mobile number.');
      return;
    }
    setSendingTestFile(fileType);
    try {
      const response = await timetableApi.sendWhatsAppTestFile(target, fileType);
      const data = response.data || response;
      const outcome = describeWhatsAppTestOutcome(data.status, fileType.toUpperCase(), target, data.message);
      toast[outcome.kind](outcome.title, outcome.message);
    } catch (err: any) {
      toast.error('Send Failed', `Failed to send test ${fileType}: ${err?.message || 'Unknown error'}`);
    } finally {
      setSendingTestFile(null);
    }
  };

  const handleDispatchPdf = async () => {
    if (pdfTestOnly && !pdfTestOverride.trim()) {
      toast.warning('Input Required', 'Please enter your mobile number for test dispatch.');
      return;
    }
    setDispatchingPdf(true);
    setPdfDispatchResult(null);
    try {
      const rawVid = getActiveVersion();
      const parsedVid = rawVid != null ? Number(rawVid) : NaN;
      const activeVid = Number.isFinite(parsedVid)
        ? parsedVid
        : (versionsList.find(v => v.is_current)?.id ?? versionsList[0]?.id);
      const res = await timetableApi.dispatchFacultyTimetablePdf({
        version_id: activeVid,
        test_phone_override: pdfTestOnly ? pdfTestOverride.trim() : undefined,
        max_faculty: pdfDispatchMode === 'all' ? 2 : 5,
        mode: pdfDispatchMode,
        format: pdfDispatchFormat,
      });
      const data = res.data || res;
      setPdfDispatchResult(data);
      toast.success(
        'Schedule Dispatched',
        data.mode === 'NEW_TIMETABLE_BROADCAST'
          ? `Dispatched schedule files to ${data.dispatched_count} faculty via WhatsApp!`
          : `Dispatched schedule files to ${data.dispatched_count} modified faculty via WhatsApp!`
      );
    } catch (err: any) {
      toast.error('Dispatch Failed', `Dispatch failed: ${err.message || 'Unknown error'}`);
    } finally {
      setDispatchingPdf(false);
    }
  };

  // Fetch initial settings from backend API
  useEffect(() => {
    if (!authChecked || !isInstitutionAdmin) return;
    let cancelled = false;
    timetableApi.getSettings()
      .then(res => {
        const data = res.data || res;
        if (!cancelled) {
          if (data.profile) setProfile(prev => ({ ...prev, ...data.profile }));
          setSettingsLoadError(null);
          setSettingsLoaded(true);
        }
      })
      .catch(() => {
        if (!cancelled) setSettingsLoadError('Settings could not be loaded. Reconnect and retry before saving.');
      });
    return () => { cancelled = true; };
  }, [authChecked, isInstitutionAdmin, settingsLoadKey]);

  useEffect(() => {
    if (!authChecked || !isInstitutionAdmin) return;
    void fetchSettingsHistory();
  }, [authChecked, isInstitutionAdmin, settingsLoadKey]);


  const handleSaveAll = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settingsLoaded || activeTab !== 'profile') {
      setSettingsLoadError('Settings must load successfully before they can be saved.');
      return;
    }
    setSaving(true);
    try {
      await timetableApi.updateSettings({ profile }, settingsHistory?.current_revision);
      await fetchSettingsHistory();
      toast.success('Profile Saved', 'Coordinator profile changes were saved.');
      setSavedSettingsSnapshot(settingsSnapshot);
    } catch (err: any) {
      toast.error('Save Failed', err?.response?.data?.detail || err?.message || 'Could not save system settings.');
    } finally {
      setSaving(false);
    }
  };

  const handleRollbackSettings = async () => {
    if (rollbackTarget === null || !settingsHistory || !settingsHistory.integrity_verified) return;
    const reason = rollbackReason.trim();
    if (reason.length < 5) return;
    setRollingBack(true);
    try {
      const response = await timetableApi.rollbackSettings({
        target_revision: rollbackTarget,
        expected_revision: settingsHistory.current_revision,
        reason,
      });
      const restoredProfile = { ...profile, ...response.data.profile };
      setProfile(restoredProfile);
      setSavedSettingsSnapshot(JSON.stringify(restoredProfile));
      setRollbackTarget(null);
      setRollbackReason('');
      await fetchSettingsHistory();
      toast.success('Profile Restored', `Revision ${response.data.target_revision} was restored as a new revision.`);
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Could not restore this profile revision.';
      toast.error('Restore Failed', message);
      await fetchSettingsHistory();
    } finally {
      setRollingBack(false);
    }
  };

  return (
    <div className="space-y-4 w-full max-w-full pb-8">

      {/* Unified Settings Header & Navigation Bar */}
      <div className="bg-white dark:bg-slate-900 p-3 sm:p-3.5 rounded-2xl border border-slate-200/90 dark:border-slate-800 shadow-2xs">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-2.5 pb-2 border-b border-slate-100 dark:border-slate-800">
          <div>
            <div className="inline-flex items-center gap-1.5 px-2 py-0.5 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 rounded-full text-[11px] font-bold border border-blue-100 dark:border-blue-800">
              <Shield className="w-3 h-3" /> System Settings &amp; Resource Registry
            </div>
            <h1 className="text-xl sm:text-2xl font-black text-slate-900 dark:text-white tracking-tight mt-0.5">
              System Settings &amp; Operations Control
            </h1>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {activeTab === 'telemetry' && (
              <div className="flex items-center gap-2 px-3 py-1.5 bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-mono">
                <span className={`w-2 h-2 rounded-full ${connectionStatus === 'connected' ? 'bg-emerald-500 animate-ping' : 'bg-amber-500'}`} />
                <span className="font-bold text-slate-700 dark:text-slate-200">
                  {connectionStatus.toUpperCase()}
                </span>
                <span className="text-slate-400 text-[10px]">RTT: {latencyRttMs}ms</span>
              </div>
            )}
            {activeTab === 'telemetry' && (
              <button
                onClick={fetchTelemetry}
                disabled={loadingTelemetry}
                className="inline-flex items-center gap-1.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 text-slate-700 dark:text-slate-200 px-3 py-1.5 rounded-xl font-bold text-xs cursor-pointer transition-all shrink-0"
              >
                <RefreshCw className={`w-3.5 h-3.5 text-blue-500 ${loadingTelemetry ? 'animate-spin' : ''}`} />
                <span>Refresh Telemetry</span>
              </button>
            )}
            {hasUnsavedSettings && (
              <span role="status" className="text-xs font-semibold text-amber-700 dark:text-amber-300">
                Unsaved changes
              </span>
            )}
            {activeTab === 'profile' && <button
              onClick={handleSaveAll}
              disabled={saving || !settingsLoaded || settingsHistoryLoading}
              className="inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white px-3.5 py-1.5 rounded-xl font-bold text-xs shadow-xs cursor-pointer transition-colors shrink-0 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Save className="w-3.5 h-3.5" />
              <span>{saving ? 'Saving...' : !settingsLoaded ? (settingsLoadError ? 'Settings Unavailable' : 'Loading Settings...') : settingsHistoryLoading ? 'Loading Revision History...' : 'Save Profile Changes'}</span>
            </button>}
          </div>
        </div>

        {/* Integrated Settings Tab Pill Selector */}
        <div role="tablist" aria-label="Settings sections" className="flex items-center gap-1.5 pt-2 overflow-x-auto scrollbar-none flex-wrap">
          <button
            role="tab"
            aria-selected={activeTab === 'profile'}
            onClick={() => setActiveTab('profile')}
            className={`flex items-center gap-1 px-2.5 py-1 rounded-xl text-xs font-bold transition-colors shrink-0 cursor-pointer ${
              activeTab === 'profile' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            <User className="w-3.5 h-3.5" /> Coordinator Profile
          </button>

          {isInstitutionAdmin && (
            <button
              role="tab"
              aria-selected={activeTab === 'users'}
              onClick={() => setActiveTab('users')}
              className={`flex items-center gap-1 px-2.5 py-1 rounded-xl text-xs font-bold transition-colors shrink-0 cursor-pointer ${
                activeTab === 'users' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
              }`}
            >
              <Shield className="w-3.5 h-3.5" /> Users &amp; Access
            </button>
          )}

          <button
            role="tab"
            aria-selected={activeTab === 'versions'}
            onClick={() => setActiveTab('versions')}
            className={`flex items-center gap-1 px-2.5 py-1 rounded-xl text-xs font-bold transition-colors shrink-0 cursor-pointer ${
              activeTab === 'versions' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            <Layers className="w-3.5 h-3.5" /> Timetable Versions
          </button>

          {isInstitutionAdmin && (
            <>
              <button
                role="tab"
                aria-selected={activeTab === 'webhooks'}
                onClick={() => setActiveTab('webhooks')}
                className={`flex items-center gap-1 px-2.5 py-1 rounded-xl text-xs font-bold transition-colors shrink-0 cursor-pointer ${
                  activeTab === 'webhooks' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
                }`}
              >
                <Bell className="w-3.5 h-3.5" /> WhatsApp &amp; Integrations
              </button>

              <button
                role="tab"
                aria-selected={activeTab === 'telemetry'}
                onClick={() => setActiveTab('telemetry')}
                className={`flex items-center gap-1 px-2.5 py-1 rounded-xl text-xs font-bold transition-colors shrink-0 cursor-pointer ${
                  activeTab === 'telemetry' ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs' : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
                }`}
              >
                <Activity className="w-3.5 h-3.5" /> System Telemetry
              </button>
            </>
          )}
        </div>
      </div>

      {settingsLoadError && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-200">
          <span>{settingsLoadError}</span>
          <button
            type="button"
            onClick={() => { setSettingsLoadError(null); setSettingsLoadKey((key) => key + 1); }}
            className="rounded-lg border border-current px-3 py-1.5 text-xs font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-current"
          >
            Retry
          </button>
        </div>
      )}

      {/* TAB 1: COORDINATOR PROFILE */}
      {activeTab === 'profile' && authChecked && !isInstitutionAdmin && (
        <div className="rounded-3xl border border-slate-200/90 bg-white p-6 text-sm text-slate-600 shadow-xs dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">
          Institution profile settings, user management, integrations, and telemetry are managed by an Administrator. You can update your own password below.
        </div>
      )}

      {activeTab === 'profile' && isInstitutionAdmin && (
        <form onSubmit={handleSaveAll} className="bg-white dark:bg-slate-900 p-6 rounded-3xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-6">
          <fieldset disabled={!settingsLoaded || saving || settingsHistoryLoading} className="m-0 min-w-0 border-0 p-0">
          <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-4">
            <div className="flex items-center gap-3">
              <div className="p-2.5 bg-blue-50 dark:bg-blue-950/60 rounded-2xl text-blue-600 dark:text-blue-400">
                <User className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Timetable Coordinator Profile</h3>
              <p className="text-xs text-slate-500">Institutional coordinator contact record. Export stamping is not currently connected to this record.</p>
              </div>
            </div>
            <span className="px-2.5 py-1 rounded-full bg-blue-50 text-blue-700 font-bold text-xs">👑 Coordinator Role</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5 text-xs">
            <div>
              <label htmlFor="settings-coordinator-name" className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Coordinator Name</label>
              <input
                id="settings-coordinator-name"
                type="text"
                value={profile.name}
                onChange={e => setProfile({ ...profile, name: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <div>
              <label htmlFor="settings-employee-id" className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Employee ID</label>
              <input
                id="settings-employee-id"
                type="text"
                value={profile.employee_id}
                onChange={e => setProfile({ ...profile, employee_id: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <div>
              <label htmlFor="settings-designation" className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Designation Rank</label>
              <input
                id="settings-designation"
                type="text"
                value={profile.designation}
                onChange={e => setProfile({ ...profile, designation: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <div>
              <label htmlFor="settings-department" className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Department</label>
              <input
                id="settings-department"
                type="text"
                value={profile.department}
                onChange={e => setProfile({ ...profile, department: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <div>
              <label htmlFor="settings-email" className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Institutional Email</label>
              <input
                id="settings-email"
                type="email"
                value={profile.email}
                onChange={e => setProfile({ ...profile, email: e.target.value })}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white font-bold focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <div>
              <label htmlFor="settings-office" className="block font-bold text-slate-700 dark:text-slate-300 mb-1.5">Office Location</label>
              <input
                id="settings-office"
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
          </fieldset>
        </form>
      )}

      {activeTab === 'profile' && isInstitutionAdmin && (
        <section aria-labelledby="settings-history-title" className="space-y-4 rounded-3xl border border-slate-200/90 bg-white p-5 shadow-xs dark:border-slate-800 dark:bg-slate-900 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3 dark:border-slate-800">
            <div>
              <h2 id="settings-history-title" className="flex items-center gap-2 text-base font-extrabold text-slate-900 dark:text-white">
                <History aria-hidden="true" className="h-4 w-4 text-blue-600 dark:text-blue-400" /> Profile revision history
              </h2>
              <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">
                Changes are tenant-scoped and immutable. Restoring a revision creates a new audit entry.
              </p>
            </div>
            <button
              type="button"
              onClick={() => void fetchSettingsHistory()}
              disabled={settingsHistoryLoading}
              className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
            >
              <RefreshCw aria-hidden="true" className={`h-3.5 w-3.5 ${settingsHistoryLoading ? 'animate-spin' : ''}`} />
              Refresh history
            </button>
          </div>

          {settingsHistoryError && (
            <div role="alert" className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2.5 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-100">
              {settingsHistoryError}
            </div>
          )}

          {settingsHistory && (
            <>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="rounded-full border border-slate-200 px-2.5 py-1 font-semibold text-slate-700 dark:border-slate-700 dark:text-slate-200">
                  Current revision: {settingsHistory.current_revision}
                </span>
                <span className={`rounded-full border px-2.5 py-1 font-semibold ${settingsHistory.integrity_verified
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-200'
                  : 'border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-200'
                }`}>
                  {settingsHistory.integrity_verified ? 'History integrity verified' : 'History integrity check failed'}
                </span>
              </div>

              {!settingsHistory.integrity_verified && (
                <p role="alert" className="text-xs font-semibold text-rose-700 dark:text-rose-300">
                  Restore is disabled because the revision chain could not be verified.
                </p>
              )}

              {settingsHistory.truncated && (
                <p className="text-xs text-slate-600 dark:text-slate-300">Showing the 50 most recent revisions.</p>
              )}

              {settingsHistory.entries.length === 0 ? (
                <p className="rounded-xl bg-slate-50 px-3 py-4 text-sm text-slate-600 dark:bg-slate-800/60 dark:text-slate-300">
                  No profile changes have been recorded yet. The first save creates the baseline and revision history.
                </p>
              ) : (
                <ol className="space-y-2" aria-label="Coordinator profile revisions">
                  {settingsHistory.entries.map((entry) => (
                    <li key={entry.revision} className="grid gap-3 rounded-xl border border-slate-200 p-3 dark:border-slate-800 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2 text-xs">
                          <span className="font-bold text-slate-900 dark:text-white">Revision {entry.revision}</span>
                          <span className="rounded-full bg-slate-100 px-2 py-0.5 font-semibold text-slate-700 dark:bg-slate-800 dark:text-slate-200">{entry.action}</span>
                          <time dateTime={entry.created_at} className="text-slate-600 dark:text-slate-300">
                            {new Date(entry.created_at).toLocaleString()}
                          </time>
                        </div>
                        <p className="mt-1 break-words text-xs text-slate-700 dark:text-slate-200">{entry.reason}</p>
                        <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">Actor: {entry.actor_id}</p>
                      </div>
                      {entry.revision !== settingsHistory.current_revision && entry.action !== 'BASELINE' && (
                        <button
                          type="button"
                          onClick={() => { setRollbackTarget(entry.revision); setRollbackReason(''); }}
                          disabled={!settingsHistory.integrity_verified || rollingBack}
                          className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border border-amber-300 px-3 py-2 text-xs font-semibold text-amber-900 hover:bg-amber-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 disabled:cursor-not-allowed disabled:opacity-50 dark:border-amber-800 dark:text-amber-200 dark:hover:bg-amber-950/40"
                        >
                          <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" /> Restore revision
                        </button>
                      )}
                    </li>
                  ))}
                </ol>
              )}
            </>
          )}

          {rollbackTarget !== null && (
            <div role="group" aria-labelledby="settings-rollback-title" className="space-y-3 rounded-2xl border border-amber-300 bg-amber-50/70 p-4 dark:border-amber-900 dark:bg-amber-950/20">
              <div>
                <h3 id="settings-rollback-title" className="text-sm font-bold text-amber-950 dark:text-amber-100">
                  Restore revision {rollbackTarget}?
                </h3>
                <p className="mt-1 text-xs text-amber-900 dark:text-amber-200">
                  Current profile values will be replaced. A new revision will preserve this action in the audit history.
                </p>
              </div>
              <div>
                <label htmlFor="settings-rollback-reason" className="mb-1 block text-xs font-semibold text-slate-800 dark:text-slate-100">
                  Reason for restore
                </label>
                <textarea
                  id="settings-rollback-reason"
                  value={rollbackReason}
                  onChange={(event) => setRollbackReason(event.target.value)}
                  minLength={5}
                  maxLength={500}
                  rows={2}
                  required
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-600 dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                  placeholder="Explain why this profile revision should be restored"
                />
              </div>
              <div className="flex flex-wrap justify-end gap-2">
                <button
                  type="button"
                  onClick={() => { setRollbackTarget(null); setRollbackReason(''); }}
                  disabled={rollingBack}
                  className="min-h-10 rounded-xl border border-slate-300 px-3 py-2 text-xs font-semibold text-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-500 disabled:opacity-50 dark:border-slate-700 dark:text-slate-200"
                >Cancel</button>
                <button
                  type="button"
                  onClick={() => void handleRollbackSettings()}
                  disabled={rollingBack || rollbackReason.trim().length < 5 || !settingsHistory?.integrity_verified}
                  className="inline-flex min-h-10 items-center gap-2 rounded-xl bg-amber-700 px-3 py-2 text-xs font-bold text-white hover:bg-amber-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {rollingBack ? <RefreshCw aria-hidden="true" className="h-3.5 w-3.5 animate-spin" /> : <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />}
                  {rollingBack ? 'Restoring…' : 'Restore profile'}
                </button>
              </div>
            </div>
          )}
        </section>
      )}

      {activeTab === 'profile' && <ChangePasswordCard />}

      {/* TAB: USERS & RBAC MANAGEMENT */}
      {activeTab === 'users' && isInstitutionAdmin && <UserManagementPanel />}

      {/* TAB 2: TIMETABLE VERSIONS & ARCHIVE MANAGEMENT */}
      {activeTab === 'versions' && (
        <div className="bg-white dark:bg-slate-900 p-4 sm:p-5 rounded-2xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-3">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-3">
            <div className="flex items-center gap-2.5">
              <div className="p-2 bg-indigo-50 dark:bg-indigo-950/60 rounded-xl text-indigo-600 dark:text-indigo-400">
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
          <div className="flex items-center gap-1.5 border-b border-slate-100 dark:border-slate-800 pb-1.5">
            <button
              type="button"
              onClick={() => setVersionsSubTab('active')}
              className={`px-3 py-1 rounded-xl font-extrabold text-xs transition-all flex items-center gap-1.5 cursor-pointer ${
                versionsSubTab === 'active'
                  ? 'bg-indigo-600 text-white shadow-xs'
                  : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              <span>Active Versions</span>
              <span className={`px-1.5 py-0.2 rounded-full text-[11px] font-mono ${
                versionsSubTab === 'active' ? 'bg-indigo-700 text-white' : 'bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300'
              }`}>
                {versionsList.length}
              </span>
            </button>

            <button
              type="button"
              onClick={() => setVersionsSubTab('archived')}
              className={`px-3 py-1 rounded-xl font-extrabold text-xs transition-all flex items-center gap-1.5 cursor-pointer ${
                versionsSubTab === 'archived'
                  ? 'bg-indigo-600 text-white shadow-xs'
                  : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              <Archive className="w-3.5 h-3.5" />
              <span>Backup Storage &amp; Recycle Bin</span>
              <span className={`px-1.5 py-0.2 rounded-full text-[11px] font-mono ${
                versionsSubTab === 'archived' ? 'bg-indigo-700 text-white' : 'bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300'
              }`}>
                {archivedList.length}
              </span>
            </button>
          </div>

          {/* VIEW A: ACTIVE VERSIONS */}
          {versionsSubTab === 'active' && (
            <div className="space-y-2.5">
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

              {/* Search, filter, and sort */}
              {versionsList.length > 0 && (
                <div className="grid grid-cols-1 gap-2 rounded-2xl border border-slate-200/80 bg-slate-50/70 p-2 dark:border-slate-800 dark:bg-slate-800/30 md:grid-cols-[minmax(12rem,1fr)_auto_auto] md:items-center">
                  <label className="relative block min-w-0">
                    <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      type="search"
                      value={versionSearch}
                      onChange={(event) => setVersionSearch(event.target.value)}
                      placeholder="Search name, ID, notes, or date"
                      aria-label="Search timetable versions"
                      className="h-10 w-full rounded-xl border border-slate-200 bg-white pl-9 pr-3 text-sm text-slate-900 outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                    />
                  </label>

                  <label className="flex h-10 items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-400">
                    <span>Show</span>
                    <select
                      value={versionFilter}
                      onChange={(event) => setVersionFilter(event.target.value as typeof versionFilter)}
                      aria-label="Filter timetable versions by status"
                      className="min-w-0 flex-1 bg-transparent font-bold text-slate-800 outline-none dark:text-slate-100"
                    >
                      <option value="all">All versions</option>
                      <option value="protected">Active only</option>
                      <option value="deletable">Deletable only</option>
                    </select>
                  </label>

                  <label className="flex h-10 items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-400">
                    <ArrowDownUp aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
                    <span>Sort</span>
                    <select
                      value={versionSort}
                      onChange={(event) => setVersionSort(event.target.value as typeof versionSort)}
                      aria-label="Sort timetable versions"
                      className="min-w-0 flex-1 bg-transparent font-bold text-slate-800 outline-none dark:text-slate-100"
                    >
                      <option value="newest">Newest first</option>
                      <option value="oldest">Oldest first</option>
                      <option value="most-slots">Most slots</option>
                      <option value="fewest-slots">Fewest slots</option>
                    </select>
                  </label>
                </div>
              )}

              {/* Master Select All Row */}
              {versionsList.length > 0 && (
                <div className="flex items-center justify-between px-2.5 py-1.5 bg-slate-50/70 dark:bg-slate-800/30 rounded-xl border border-slate-200/60 dark:border-slate-800 text-xs text-slate-600 dark:text-slate-400">
                  <label className="flex items-center gap-2 cursor-pointer font-bold select-none">
                    <input
                      type="checkbox"
                      checked={
                        deletableVisibleVersions.length > 0 &&
                        deletableVisibleVersions.every((version) => selectedVersionIds.includes(version.id))
                      }
                      onChange={(e) => {
                        if (e.target.checked) {
                          const visibleIds = new Set(deletableVisibleVersions.map((version) => version.id));
                          setSelectedVersionIds((selected) => [...new Set([...selected, ...visibleIds])]);
                        } else {
                          const visibleIds = new Set(deletableVisibleVersions.map((version) => version.id));
                          setSelectedVersionIds((selected) => selected.filter((id) => !visibleIds.has(id)));
                        }
                      }}
                      className="rounded border-slate-300 text-red-600 focus:ring-red-500 w-4 h-4 cursor-pointer"
                    />
                    <span>Select all {deletableVisibleVersions.length} deletable results</span>
                  </label>
                  <span className="text-[11px] font-semibold text-slate-600 dark:text-slate-400">
                    Active production version is protected from deletion
                  </span>
                </div>
              )}

              {loadingVersions ? (
                <div className="py-12 flex flex-col items-center justify-center text-slate-500 dark:text-slate-400 text-xs gap-2">
                  <RefreshCw className="w-6 h-6 animate-spin text-indigo-500" />
                  <span>Loading saved timetable versions...</span>
                </div>
              ) : versionsList.length === 0 ? (
                <div className="py-12 text-center text-slate-500 dark:text-slate-400 text-xs">
                  No saved timetable versions found in database.
                </div>
              ) : visibleVersions.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-slate-300 px-6 py-10 text-center dark:border-slate-700">
                  <p className="text-sm font-bold text-slate-800 dark:text-slate-100">No versions match these filters</p>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Try a different search or show all versions.</p>
                  <button
                    type="button"
                    onClick={() => { setVersionSearch(''); setVersionFilter('all'); }}
                    className="mt-3 rounded-lg px-3 py-1.5 text-xs font-bold text-indigo-700 hover:bg-indigo-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:text-indigo-300 dark:hover:bg-indigo-950/50"
                  >
                    Clear search and filters
                  </button>
                </div>
              ) : (
                <>
                  <p className="text-xs text-slate-500 dark:text-slate-400" aria-live="polite">
                    Showing <span className="font-bold text-slate-700 dark:text-slate-200">{visibleVersions.length}</span> of {versionsList.length} versions
                  </p>
                  <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,47rem),1fr))] gap-2.5">
                  {visibleVersions.map((ver) => {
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
                        <div className="flex min-w-0 flex-1 items-start gap-3">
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

                          <div className="min-w-0 flex-1 space-y-1">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="font-extrabold text-slate-900 dark:text-white text-sm">
                                {ver.version_label || `Version #${ver.id}`}
                              </span>
                              {isProtected && (
                                <span className="px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 font-bold text-[11px] border border-emerald-200 dark:border-emerald-800 flex items-center gap-1">
                                  <Check className="w-2.5 h-2.5" /> Active Version
                                </span>
                              )}
                              <span className="px-2 py-0.5 rounded-full bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300 font-mono text-[11px]">
                                ID #{ver.id}
                              </span>
                              {ver.publication_status && ver.publication_status !== 'PUBLISHED_COMPLETE' && (
                                <span
                                  className={`px-2 py-0.5 rounded-full font-bold text-[11px] border ${
                                    ver.publication_status === 'CLASS_COMPLETE_ROOM_PENDING' || ver.publication_status === 'SCOPED_PARTIAL'
                                      ? 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800'
                                      : ver.publication_status === 'COMPLETE_READY'
                                        ? 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800'
                                        : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                                  }`}
                                  title={(ver.publish_block_reasons || []).join(' ') || ver.publication_status}
                                >
                                  {ver.publication_status === 'CLASS_COMPLETE_ROOM_PENDING'
                                    ? 'Room-Pending'
                                    : ver.publication_status === 'SCOPED_PARTIAL'
                                      ? `Partial (${ver.sections_covered ?? 0}/${ver.total_active_sections ?? 0})`
                                      : ver.publication_status === 'COMPLETE_READY'
                                        ? 'Ready to Publish'
                                        : ver.publication_status}
                                </span>
                              )}
                              {ver.source && (
                                <span className="px-2 py-0.2 rounded bg-indigo-50 dark:bg-indigo-950/60 text-indigo-600 dark:text-indigo-400 font-mono text-[11px] uppercase border border-indigo-100 dark:border-indigo-900">
                                  {ver.source}
                                </span>
                              )}
                            </div>

                            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500 tabular-nums">
                              <span><strong>Slots:</strong> {ver.slots_count || 0} scheduled</span>
                              {typeof ver.sections_covered === 'number' && (ver.total_active_sections ?? 0) > 0 && (
                                <span><strong>Sections:</strong> {ver.sections_covered}/{ver.total_active_sections}</span>
                              )}
                              <span><strong>Created:</strong> {ver.created_at_ist || ver.effective_date || 'N/A'}</span>
                              {ver.notes && <span className="truncate max-w-md"><strong>Notes:</strong> {ver.notes}</span>}
                            </div>
                          </div>
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          {!isProtected && (
                            <button
                              type="button"
                              disabled={!ver.can_publish || publishingId === ver.id}
                              onClick={() => handlePublishVersion(ver.id, ver.version_label || `Version #${ver.id}`)}
                              className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 hover:bg-emerald-100 dark:hover:bg-emerald-900/60 text-emerald-700 dark:text-emerald-300 font-bold text-xs border border-emerald-200 dark:border-emerald-800 disabled:opacity-40 disabled:cursor-not-allowed transition-all cursor-pointer"
                              title={
                                ver.can_publish
                                  ? 'Promote this complete, verified version to Active'
                                  : (ver.publish_block_reasons?.[0] || 'Version cannot be published')
                              }
                            >
                              <Check className="w-3.5 h-3.5" />
                              <span>{publishingId === ver.id ? 'Publishing...' : 'Publish'}</span>
                            </button>
                          )}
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
                      </div>
                    );
                  })}
                  </div>
                </>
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

              {/* Search and sort archived backups */}
              {archivedList.length > 0 && (
                <div className="grid grid-cols-1 gap-2 rounded-2xl border border-slate-200/80 bg-slate-50/70 p-3 dark:border-slate-800 dark:bg-slate-800/30 md:grid-cols-[minmax(12rem,1fr)_auto] md:items-center">
                  <label className="relative block min-w-0">
                    <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      type="search"
                      value={archivedSearch}
                      onChange={(event) => setArchivedSearch(event.target.value)}
                      placeholder="Search label, ID, notes, or archived by"
                      aria-label="Search archived timetable backups"
                      className="h-10 w-full rounded-xl border border-slate-200 bg-white pl-9 pr-3 text-sm text-slate-900 outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                    />
                  </label>
                  <label className="flex h-10 items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-400">
                    <ArrowDownUp aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
                    <span>Sort</span>
                    <select
                      value={archivedSort}
                      onChange={(event) => setArchivedSort(event.target.value as typeof archivedSort)}
                      aria-label="Sort archived timetable backups"
                      className="min-w-0 flex-1 bg-transparent font-bold text-slate-800 outline-none dark:text-slate-100"
                    >
                      <option value="newest">Newest archived</option>
                      <option value="oldest">Oldest archived</option>
                      <option value="most-slots">Most slots</option>
                      <option value="fewest-slots">Fewest slots</option>
                    </select>
                  </label>
                </div>
              )}

              {archivedList.length > 0 && (
                <p className="text-xs text-slate-500 dark:text-slate-400" aria-live="polite">
                  Showing <span className="font-bold text-slate-700 dark:text-slate-200">{visibleArchivedList.length}</span> of {archivedList.length} archived backups
                </p>
              )}

              {/* Master Select All Row for Archived */}
              {archivedList.length > 0 && (
                <div className="flex items-center justify-between px-3 py-2 bg-slate-50/70 dark:bg-slate-800/30 rounded-xl border border-slate-200/60 dark:border-slate-800 text-xs text-slate-600 dark:text-slate-400">
                  <label className="flex items-center gap-2 cursor-pointer font-bold select-none">
                    <input
                      type="checkbox"
                      checked={
                        visibleArchivedList.length > 0 &&
                        visibleArchivedList.every((backup) => selectedArchivedIds.includes(backup.backup_id))
                      }
                      onChange={(e) => {
                        if (e.target.checked) {
                          const visibleIds = new Set(visibleArchivedList.map((backup) => backup.backup_id));
                          setSelectedArchivedIds((selected) => [...new Set([...selected, ...visibleIds])]);
                        } else {
                          const visibleIds = new Set(visibleArchivedList.map((backup) => backup.backup_id));
                          setSelectedArchivedIds((selected) => selected.filter((id) => !visibleIds.has(id)));
                        }
                      }}
                      className="rounded border-slate-300 text-red-600 focus:ring-red-500 w-4 h-4 cursor-pointer"
                    />
                    <span>Select all {visibleArchivedList.length} matching backups</span>
                  </label>
                  <span className="text-[11px] font-semibold text-slate-600 dark:text-slate-400">
                    {selectedArchivedIds.length} selected total
                  </span>
                </div>
              )}

              {loadingArchived ? (
                <div className="py-12 flex flex-col items-center justify-center text-slate-500 dark:text-slate-400 text-xs gap-2">
                  <RefreshCw className="w-6 h-6 animate-spin text-emerald-500" />
                  <span>Loading backup storage records...</span>
                </div>
              ) : archivedList.length === 0 ? (
                <div className="py-16 text-center space-y-2 bg-slate-50/50 dark:bg-slate-800/30 rounded-2xl border border-dashed border-slate-200 dark:border-slate-800 p-8">
                  <Archive className="w-10 h-10 text-slate-300 dark:text-slate-600 mx-auto" />
                  <h4 className="font-bold text-sm text-slate-700 dark:text-slate-300">
                    Backup Storage is Empty
                  </h4>
                  <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">
                    When versions are deleted, they are securely preserved in the PostgreSQL backup table and will appear here so you can restore them at any time.
                  </p>
                </div>
              ) : visibleArchivedList.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-slate-300 px-6 py-10 text-center dark:border-slate-700">
                  <p className="text-sm font-bold text-slate-800 dark:text-slate-100">No backups match this search</p>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Try another label, ID, note, or archived-by name.</p>
                  <button
                    type="button"
                    onClick={() => setArchivedSearch('')}
                    className="mt-3 rounded-lg px-3 py-1.5 text-xs font-bold text-indigo-700 hover:bg-indigo-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 dark:text-indigo-300 dark:hover:bg-indigo-950/50"
                  >
                    Clear search
                  </button>
                </div>
              ) : (
                <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,47rem),1fr))] gap-2.5">
                  {visibleArchivedList.map((backup) => {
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
                        <div className="flex min-w-0 flex-1 items-start gap-3">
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

                          <div className="min-w-0 flex-1 space-y-1">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="font-extrabold text-slate-900 dark:text-white text-sm">
                                {backup.version_label}
                              </span>
                              <span className="px-2 py-0.5 rounded-full bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300 font-bold text-[11px] border border-amber-200 dark:border-amber-800">
                                Archived Backup
                              </span>
                              <span className="px-2 py-0.5 rounded-full bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300 font-mono text-[11px]">
                                Orig ID #{backup.original_version_id}
                              </span>
                              <span className="px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 font-bold text-[11px]">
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
                            className="p-2 rounded-xl hover:bg-red-50 dark:hover:bg-red-950/40 text-slate-500 dark:text-slate-400 hover:text-red-600 dark:hover:text-red-400 transition-all cursor-pointer"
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
                  <span className="text-[11px] font-semibold text-slate-600 dark:text-slate-400 block">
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
                className="text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 p-1 cursor-pointer"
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
                              <span className="px-1.5 py-0.2 rounded font-mono text-[11px] bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300">
                                Backup #{ver.backup_id} (Orig #{ver.original_version_id})
                              </span>
                            ) : (
                              <span className="px-1.5 py-0.2 rounded font-mono text-[11px] bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300">
                                ID #{ver.id}
                              </span>
                            )}
                          </div>
                          <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                            {isBackup
                              ? `Archived: ${ver.deleted_at_ist || 'N/A'} (by ${ver.deleted_by || 'Coordinator'})`
                              : `Created: ${ver.created_at_ist || ver.effective_date || 'N/A'}`}
                          </span>
                        </div>

                        <span className="px-2 py-0.5 rounded-full bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 font-extrabold text-[11px] border border-indigo-200 dark:border-indigo-800 shrink-0">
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
                      <span className="text-emerald-600 dark:text-emerald-400 font-black text-[11px] flex items-center gap-1">
                        <CheckCheck className="w-3.5 h-3.5" /> Authorization Phrase Verified
                      </span>
                    ) : (
                      <span className="text-slate-500 dark:text-slate-400 font-medium text-[11px]">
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
        <div className="space-y-4">
          {/* Outbound Webhooks Card */}
          <section className="min-w-0 bg-white dark:bg-slate-900 p-4 sm:p-5 rounded-2xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-4">
            <div className="flex items-start gap-3 border-b border-slate-100 dark:border-slate-800 pb-3">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-indigo-50 dark:bg-indigo-950/60 rounded-xl text-indigo-600 dark:text-indigo-400 shrink-0">
                  <Bell className="w-4 h-4" />
                </div>
                <div className="min-w-0">
                  <h3 className="font-extrabold text-sm text-slate-900 dark:text-white">Outbound Event Webhooks</h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Slack, Teams, and ERP event delivery is not connected to a backend consumer yet.</p>
                </div>
              </div>
            </div>

            <p className="text-xs text-slate-600 dark:text-slate-300" role="status">
              No webhook URLs are collected or stored here. Configure an integration only after its authenticated delivery and retry workflow is implemented.
            </p>
          </section>

          {/* WhatsApp Substitute Gateway Card */}
          <section className="min-w-0 bg-white dark:bg-slate-900 p-4 sm:p-5 rounded-2xl border border-slate-200/90 dark:border-slate-800 shadow-xs space-y-4">
            <div className="flex flex-col xl:flex-row xl:items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3 gap-3">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-emerald-50 dark:bg-emerald-950/60 rounded-xl text-emerald-600 dark:text-emerald-400 shrink-0">
                  <MessageSquare className="w-4 h-4" />
                </div>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="font-extrabold text-sm text-slate-900 dark:text-white">WhatsApp Substitute Dispatcher</h3>
                    {gatewayMode === 'waha' && (
                      <span aria-live="polite" className={`px-2.5 py-0.5 rounded-full font-mono text-[11px] font-bold flex items-center gap-1.5 ${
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
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Manage gateway access, test delivery, and configure substitute dispatch.</p>
                </div>
              </div>

              {/* Mode Switcher Tabs */}
              <div className="flex w-full flex-wrap items-center bg-slate-100 dark:bg-slate-800/80 p-1 rounded-xl text-xs font-semibold xl:w-auto">
                <button
                  type="button"
                  onClick={() => handleModeChange('waha')}
                  aria-pressed={gatewayMode === 'waha'}
                  className={`flex-1 px-2.5 py-2 rounded-lg transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 xl:flex-none ${
                    gatewayMode === 'waha'
                      ? 'bg-white dark:bg-slate-900 text-indigo-600 dark:text-indigo-400 shadow-xs font-bold'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100'
                  }`}
                >
                  WAHA (Free Docker)
                </button>
                <button
                  type="button"
                  onClick={() => handleModeChange('console')}
                  aria-pressed={gatewayMode === 'console'}
                  className={`flex-1 px-2.5 py-2 rounded-lg transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 xl:flex-none ${
                    gatewayMode === 'console'
                      ? 'bg-white dark:bg-slate-900 text-indigo-600 dark:text-indigo-400 shadow-xs font-bold'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100'
                  }`}
                >
                  Console Sim
                </button>
              </div>
            </div>

            {/* WAHA SELF-HOSTED GATEWAY PANEL */}
            {gatewayMode === 'waha' && (
              <div className="space-y-4">
                {gatewayStatus?.status && gatewayStatus.status !== 'WORKING' && (
                  <div
                    role={gatewayStatus.status === 'FAILED' || gatewayStatus.status === 'UNREACHABLE' ? 'alert' : 'status'}
                    className={`rounded-xl border px-4 py-3 text-sm ${
                      gatewayStatus.status === 'FAILED' || gatewayStatus.status === 'UNREACHABLE'
                        ? 'border-rose-300 bg-rose-50 text-rose-950 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-100'
                        : 'border-amber-300 bg-amber-50 text-amber-950 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-100'
                    }`}
                  >
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                      <div>
                        <p className="font-bold">
                          {gatewayStatus.status === 'FAILED'
                            ? 'WhatsApp session failed'
                            : gatewayStatus.status === 'SCAN_QR_CODE'
                              ? 'WhatsApp is waiting for device pairing'
                              : gatewayStatus.status === 'UNREACHABLE'
                                ? 'WhatsApp gateway status could not be reached'
                                : `WhatsApp session is ${String(gatewayStatus.status).toLowerCase().replaceAll('_', ' ')}`}
                        </p>
                        <p className="mt-1 text-xs">
                          {isPlatformAdmin
                            ? gatewayStatus.status === 'FAILED'
                              ? 'Request a session restart. After it recovers, refresh and scan the QR code if pairing is requested.'
                              : gatewayStatus.status === 'SCAN_QR_CODE'
                                ? 'A platform administrator must scan the current QR code from the WhatsApp account’s Linked Devices screen.'
                                : 'Check the WhatsApp gateway service, then refresh this status. Pairing and restart controls require platform administrator access.'
                            : 'Pairing and restart controls require a platform administrator. Ask one to restore the shared session; WhatsApp dispatch may remain unavailable until it is connected.'}
                        </p>
                      </div>
                      {isPlatformAdmin && gatewayStatus.status === 'FAILED' && (
                        <button
                          type="button"
                          onClick={handleRestartSession}
                          disabled={restartingSession}
                          className="inline-flex min-h-10 shrink-0 items-center justify-center rounded-lg border border-current/20 bg-white/70 px-3 py-2 text-xs font-bold hover:bg-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60 dark:bg-slate-900/60 dark:hover:bg-slate-900"
                        >
                          {restartingSession ? 'Restarting…' : 'Restart session'}
                        </button>
                      )}
                    </div>
                  </div>
                )}
                {gatewayStatus?.status === 'WORKING' ? (
                  /* Connected State Card */
                  <div className="p-4 rounded-2xl bg-emerald-50/60 dark:bg-emerald-950/20 border border-emerald-500/30 flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
                    <div className="flex items-center gap-3.5">
                      <div className="p-3 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 rounded-2xl shrink-0">
                        <CheckCircle2 className="w-6 h-6" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">Department Gateway Connected</h4>
                          <span className="px-2 py-0.5 rounded-md bg-emerald-500/20 text-emerald-600 dark:text-emerald-400 text-[11px] font-mono font-bold">
                            ONLINE
                          </span>
                        </div>
                        <p className="text-xs text-slate-600 dark:text-slate-300 font-mono mt-0.5">
                          Linked Phone: +{gatewayStatus.phone || '91XXXXXXXXXX'} {gatewayStatus.push_name ? `(${gatewayStatus.push_name})` : ''}
                        </p>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                          Engine: {gatewayStatus.engine || 'WEBJS'} • Zero per-message API fees • Unlimited two-way dispatching
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2.5 w-full md:w-auto justify-end">
                      <PlatformWahaSessionGate isPlatformAdmin={isPlatformAdmin}>
                        <button
                          type="button"
                          onClick={handleRestartSession}
                          disabled={restartingSession}
                          className="min-h-10 px-3.5 py-2 rounded-xl text-xs font-bold text-slate-700 dark:text-slate-300 bg-slate-200/70 dark:bg-slate-800 hover:bg-slate-300 dark:hover:bg-slate-700 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2"
                        >
                          {restartingSession ? 'Restarting...' : 'Unlink / Re-pair'}
                        </button>
                      </PlatformWahaSessionGate>
                    </div>
                  </div>
                ) : (
                  /* QR Code Pairing Card */
                  <PlatformWahaSessionGate isPlatformAdmin={isPlatformAdmin}>
                  <div className="p-4 sm:p-5 rounded-2xl bg-slate-50 dark:bg-slate-800/40 border border-slate-200/80 dark:border-slate-800 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <QrCode className="w-5 h-5 text-indigo-600 dark:text-indigo-400" />
                        <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">Pair Department WhatsApp Account</h4>
                      </div>
                      <button
                        type="button"
                        onClick={() => { setQrImageUrl(null); setQrKey(Date.now()); fetchGatewayStatus(); }}
                        className="inline-flex min-h-10 items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold text-indigo-600 dark:text-indigo-400 hover:bg-indigo-50 dark:hover:bg-indigo-950/40 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2"
                      >
                        <RefreshCw className="w-3.5 h-3.5" />
                        Refresh QR
                      </button>
                    </div>

                    <div className="flex flex-col md:flex-row items-center gap-8 justify-center py-2">
                      <div className="p-3 bg-white rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700">
                        {qrImageUrl ? (
                          <img src={qrImageUrl} alt="WhatsApp Pairing QR Code" className="w-48 h-48 object-contain" />
                        ) : (
                          <div className="w-48 h-48 flex items-center justify-center text-center text-xs text-slate-500 dark:text-slate-400" role={qrLoadError ? 'alert' : 'status'}>
                            {qrLoadError || 'Loading pairing QR…'}
                          </div>
                        )}
                      </div>

                      <div className="space-y-3 max-w-sm text-xs text-slate-600 dark:text-slate-300">
                        <div className="flex items-start gap-2.5">
                          <span className="flex items-center justify-center w-5 h-5 rounded-full bg-indigo-600 text-white font-bold text-[11px] shrink-0 mt-0.5">1</span>
                          <p>Open <b>WhatsApp</b> on the designated department smartphone.</p>
                        </div>
                        <div className="flex items-start gap-2.5">
                          <span className="flex items-center justify-center w-5 h-5 rounded-full bg-indigo-600 text-white font-bold text-[11px] shrink-0 mt-0.5">2</span>
                          <p>Go to <b>Settings</b> or <b>⋮ (Menu)</b> and tap <b>Linked Devices</b>.</p>
                        </div>
                        <div className="flex items-start gap-2.5">
                          <span className="flex items-center justify-center w-5 h-5 rounded-full bg-indigo-600 text-white font-bold text-[11px] shrink-0 mt-0.5">3</span>
                          <p>Tap <b>Link a Device</b> and point your phone at this screen.</p>
                        </div>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400 pt-1">
                          * Session tokens are persisted securely in <code>waha_sessions/</code> and automatically restore across server reboots.
                        </p>
                      </div>
                    </div>
                  </div>
                  </PlatformWahaSessionGate>
                )}

                {/* Test Dispatch Sub-Bar */}
                <div className="p-3 sm:p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/40 border border-slate-200/80 dark:border-slate-800 flex flex-col gap-3 text-xs">
                  <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
                    <div className="flex min-w-0 flex-col sm:flex-row sm:items-center gap-2 w-full lg:w-auto">
                      <Smartphone className="w-4 h-4 text-slate-500" />
                      <label htmlFor="whatsapp-test-phone" className="font-bold text-slate-700 dark:text-slate-300 whitespace-nowrap">Test Phone</label>
                      <input
                        id="whatsapp-test-phone"
                        type="tel"
                        inputMode="tel"
                        placeholder="+919876543210"
                        value={testPhone}
                        onChange={e => setTestPhone(e.target.value)}
                        className="w-full sm:w-48 min-w-0 px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 font-mono text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                    <div className="flex flex-wrap items-center gap-2 w-full lg:w-auto">
                      <button
                        type="button"
                        onClick={handleSendTestMessage}
                        disabled={sendingTest}
                        className="inline-flex min-h-10 items-center justify-center gap-1.5 rounded-xl bg-indigo-600 px-3 py-2 text-xs font-bold text-white transition-colors hover:bg-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        <Send className="w-3.5 h-3.5" />
                        {sendingTest ? 'Sending...' : 'Send Text'}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSendTestFile('pdf')}
                        disabled={!!sendingTestFile}
                        className="inline-flex min-h-10 items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700 transition-colors hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
                      >
                        <FileText className="w-3.5 h-3.5" />
                        {sendingTestFile === 'pdf' ? 'Sending...' : 'Test PDF'}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSendTestFile('xlsx')}
                        disabled={!!sendingTestFile}
                        className="inline-flex min-h-10 items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700 transition-colors hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
                      >
                        <FileText className="w-3.5 h-3.5" />
                        {sendingTestFile === 'xlsx' ? 'Sending...' : 'Test Excel (.xlsx)'}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSendTestFile('image')}
                        disabled={!!sendingTestFile}
                        className="inline-flex min-h-10 items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700 transition-colors hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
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

            {/* Runtime currently owns this value; the legacy stored preference is not consumed. */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-xl border border-slate-200/80 dark:border-slate-700/80 bg-slate-50 dark:bg-slate-800/40 px-4 py-3 text-xs">
              <div className="flex min-w-0 items-start gap-3">
                <Clock className="w-4 h-4 text-slate-500 shrink-0 mt-0.5" />
                <div>
                  <span className="font-bold text-slate-700 dark:text-slate-300">Substitute Response Timeout</span>
                  <p className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">The service currently applies a fixed 15-minute timeout; this value cannot be changed from Settings.</p>
                </div>
              </div>

              <span className="rounded-lg bg-slate-100 px-3 py-1.5 font-bold text-slate-700 dark:bg-slate-700 dark:text-slate-200">15 minutes</span>
            </div>

            {/* Targeted Faculty Timetable PDF Dispatch Card */}
            <section className="rounded-2xl border border-slate-200/80 dark:border-slate-700/80 p-4 space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <div className="p-2 bg-indigo-50 dark:bg-indigo-950/60 rounded-xl text-indigo-600 dark:text-indigo-400 shrink-0">
                    <FileText className="w-4 h-4" />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-slate-800 dark:text-slate-200 text-xs">Targeted Timetable PDF Dispatch</span>
                      <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-indigo-100 text-indigo-700 dark:bg-indigo-900/50 dark:text-indigo-300">Agent 10 • PDF Engine</span>
                    </div>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">Generate and dispatch personalized A4 schedule PDFs directly to faculty via WhatsApp.</p>
                  </div>
                </div>
              </div>

              <div className="bg-slate-50 dark:bg-slate-800/60 p-3 sm:p-4 rounded-xl border border-slate-200/70 dark:border-slate-700/70 space-y-3">
                <div className="flex flex-col md:flex-row gap-4 items-start md:items-center justify-between">
                  <div className="flex flex-col sm:flex-row sm:flex-wrap items-start gap-3 text-xs font-semibold">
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
                    <label htmlFor="pdf-dispatch-test-phone" className="text-xs text-slate-500 font-semibold shrink-0">Test Phone</label>
                    <input
                      id="pdf-dispatch-test-phone"
                      type="text"
                      value={pdfTestOverride}
                      onChange={e => setPdfTestOverride(e.target.value)}
                      placeholder="e.g. +919876543210"
                      className="w-full sm:w-64 px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-white font-mono text-xs font-bold"
                    />
                    <span className="text-[11px] text-slate-500 dark:text-slate-400">All faculty schedules will be sent only to this number with faculty header tags.</span>
                  </div>
                )}

                {/* Schedule Format Selection */}
                <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs font-semibold pt-3 border-t border-slate-200/70 dark:border-slate-700/70">
                  <span className="text-slate-500 font-bold shrink-0">File Format:</span>
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      name="dispatch_format"
                      checked={pdfDispatchFormat === 'pdf'}
                      onChange={() => setPdfDispatchFormat('pdf')}
                      className="text-indigo-600 focus:ring-indigo-500"
                    />
                    <span>PDF (.pdf)</span>
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      name="dispatch_format"
                      checked={pdfDispatchFormat === 'xlsx'}
                      onChange={() => setPdfDispatchFormat('xlsx')}
                      className="text-indigo-600 focus:ring-indigo-500"
                    />
                    <span>Excel (.xlsx)</span>
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      name="dispatch_format"
                      checked={pdfDispatchFormat === 'both'}
                      onChange={() => setPdfDispatchFormat('both')}
                      className="text-indigo-600 focus:ring-indigo-500"
                    />
                    <span>Both (PDF &amp; Excel)</span>
                  </label>
                </div>

                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2">
                  <p className="min-w-0 text-[11px] text-slate-500 dark:text-slate-400">
                    {pdfDispatchMode === 'modified'
                      ? 'For an edit notification, save the change from Schedule and use its Send notification action; it uses the exact saved before/after state.'
                      : 'Initial timetable publish: Generates and dispatches schedules for all teaching faculty.'}
                  </p>
                  <button
                    type="button"
                    onClick={handleDispatchPdf}
                    disabled={dispatchingPdf || pdfDispatchMode === 'modified'}
                    className="inline-flex min-h-10 shrink-0 items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-bold text-white shadow-xs transition-colors hover:bg-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {dispatchingPdf ? (
                      <>
                        <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                        <span>Generating & Dispatching...</span>
                      </>
                    ) : (
                      <>
                        <FileText className="w-3.5 h-3.5" />
                        <span>{pdfDispatchMode === 'modified' ? 'Notify from Schedule' : `Dispatch Schedules (${pdfDispatchFormat.toUpperCase()})`}</span>
                      </>
                    )}
                  </button>
                </div>

                {pdfDispatchResult && (
                  <div className="p-3 bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-700 text-xs space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-2 font-bold text-slate-800 dark:text-slate-200">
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
            </section>

          </section>
        </div>
      )}

      {/* TAB 4: SYSTEM TELEMETRY */}
      {activeTab === 'telemetry' && (
        <div className="space-y-6">
          {/* Live Telemetry Stream Charts */}
          {(() => {
            const sys = liveTelemetry?.system;
            const db = liveTelemetry?.database;
            const red = liveTelemetry?.redis;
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
                  co2Ppm={null}
                  tempC={null}
                  noiseDb={null}
                  hvacPowerKw={null}
                  dbPoolActive={db?.pool_active ?? null}
                  dbPoolSize={db?.pool_size ?? null}
                  redisP99Ms={red?.p99_latency_ms ?? null}
                />
                <SolverAgentLivePanel
                  solverData={sol ?? null}
                  agentData={agt ?? null}
                />
                {cutoverReadiness && (
                  <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/90 dark:border-slate-800 p-4 shadow-2xs space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <ShieldCheck className={`w-4 h-4 ${cutoverReadiness.overall_verdict === 'GO' ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}`} />
                        <h3 className="text-sm font-black text-slate-900 dark:text-white">
                          Staging &amp; Production Cutover Readiness Gate
                        </h3>
                      </div>
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-xs font-black tabular-nums border ${
                          cutoverReadiness.overall_verdict === 'GO'
                            ? 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800'
                            : 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-800'
                        }`}
                      >
                        {cutoverReadiness.overall_verdict} ({cutoverReadiness.passed_count}/{cutoverReadiness.total_checks} Passed)
                      </span>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                      {cutoverReadiness.checks.map((chk) => (
                        <div
                          key={chk.id}
                          className="p-3 rounded-xl border border-slate-200/80 dark:border-slate-800 bg-slate-50/60 dark:bg-slate-800/40 flex items-start justify-between gap-2"
                        >
                          <div className="min-w-0">
                            <p className="text-xs font-extrabold text-slate-900 dark:text-white">{chk.name}</p>
                            <p className="text-[11px] text-slate-600 dark:text-slate-300 mt-0.5 text-pretty">{chk.summary}</p>
                          </div>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-black shrink-0 border ${
                              chk.status === 'PASS'
                                ? 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800'
                                : chk.status === 'WARN'
                                  ? 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800'
                                  : 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-800'
                            }`}
                          >
                            {chk.status}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            );
          })()}
        </div>
      )}
    </div>
  );
}
