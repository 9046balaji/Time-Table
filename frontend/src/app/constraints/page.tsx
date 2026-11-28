'use client';

import React, { useState, useEffect, useMemo, useRef } from 'react';
import Link from 'next/link';
import {
  Shield,
  ShieldAlert,
  Lock,
  Unlock,
  Sliders,
  Plus,
  RotateCcw,
  Search,
  Filter,
  CheckCircle2,
  AlertTriangle,
  Info,
  Edit3,
  Trash2,
  Save,
  X,
  Sparkles,
  Layers,
  Building2,
  UserCheck,
  Clock,
  BookOpen,
  ArrowLeft,
  Settings,
  HelpCircle,
  Download,
  LayoutGrid,
  List,
  ChevronDown,
  ChevronUp,
  Check,
  Flame,
  SlidersHorizontal,
  RefreshCw,
  ExternalLink,
  Code2,
  GraduationCap,
  FolderTree,
  Maximize2,
  Minimize2,
  ArrowUpDown,
} from 'lucide-react';
import { constraintsApi } from '@/lib/api';
import { getSavedState, saveState } from '@/lib/persistence';
import { useFocusTrap } from '@/hooks/useFocusTrap';
import { toast } from '@/hooks/useToast';
import {
  RULE_METADATA_MAP,
  DOMAIN_SECTIONS,
  DOMAIN_THEMES,
  getRuleMetadata,
  getDomainTheme,
  RuleMetadata,
  DomainSection,
  DomainTheme,
} from './rulesMetadata';

function renderDomainIcon(iconName: string, className = 'w-4 h-4') {
  switch (iconName) {
    case 'ShieldAlert':
      return <ShieldAlert className={className} />;
    case 'Sliders':
      return <Sliders className={className} />;
    case 'GraduationCap':
      return <GraduationCap className={className} />;
    case 'Clock':
      return <Clock className={className} />;
    case 'BookOpen':
      return <BookOpen className={className} />;
    case 'Building2':
      return <Building2 className={className} />;
    case 'Sparkles':
      return <Sparkles className={className} />;
    default:
      return <Shield className={className} />;
  }
}

const NON_RELAXABLE_HARD_INVARIANTS = new Set(
  Array.from({ length: 15 }, (_, idx) => `HC-${String(idx + 1).padStart(2, '0')}`)
);

function isNonRelaxableHardInvariant(item: Pick<ConstraintItem, 'code' | 'is_custom'>): boolean {
  return !item.is_custom && NON_RELAXABLE_HARD_INVARIANTS.has(item.code.toUpperCase());
}

const CUSTOM_RULE_TEMPLATES: Record<
  string,
  { label: string; defaultType: 'HARD' | 'SOFT'; params: Record<string, unknown>; hint: string }
> = {
  ban_slot: {
    label: 'Ban Time Slot (ban_slot)',
    defaultType: 'HARD',
    params: { kind: 'ban_slot', day: 'MON', period: 4 },
    hint: 'Requires day (MON–SAT) and period (1–8). Optional filters: section, year_level, subject_code, faculty_name, room_code.',
  },
  prefer_slot: {
    label: 'Prefer Time Slot (prefer_slot)',
    defaultType: 'SOFT',
    params: { kind: 'prefer_slot', day: 'TUE', period: 3 },
    hint: 'Must be SOFT type. Requires day (MON–SAT) and period (1–8). Optional filters: section, year_level, subject_code, faculty_name, room_code.',
  },
  ban_faculty_slot: {
    label: 'Ban Faculty Slot (ban_faculty_slot)',
    defaultType: 'HARD',
    params: { kind: 'ban_faculty_slot', faculty_name: 'Dr. Faculty Name', day: 'FRI', period: 6 },
    hint: 'Requires faculty_name, day (MON–SAT), and period (1–8).',
  },
  require_room_type: {
    label: 'Require Room Type (require_room_type)',
    defaultType: 'HARD',
    params: { kind: 'require_room_type', subject_code: 'CS301', room_type: 'computer_lab' },
    hint: 'Requires subject_code and room_type (e.g. classroom, computer_lab, gpu_lab).',
  },
  minimum_room_capacity: {
    label: 'Minimum Room Capacity (minimum_room_capacity)',
    defaultType: 'HARD',
    params: { kind: 'minimum_room_capacity', minimum_capacity: 60 },
    hint: 'Requires positive integer minimum_capacity. Optional filters: section, year_level, subject_code.',
  },
  faculty_allowed_sections: {
    label: 'Faculty Allowed Sections Only (faculty_allowed_sections)',
    defaultType: 'HARD',
    params: {
      kind: 'faculty_allowed_sections',
      faculty_name: 'Dr. Faculty Name',
      allowed_sections: ['II CSE-A', 'II CSE-B'],
    },
    hint: 'Restricts a faculty member exclusively to listed allowed_sections. Optional filter: subject_code.',
  },
  pin_slot: {
    label: 'Fix / Pin Section or Subject Slot (pin_slot)',
    defaultType: 'HARD',
    params: {
      kind: 'pin_slot',
      section: 'II CSE-A',
      subject_code: 'CS301',
      day: 'MON',
      period: 3,
      room_code: 'NB-601',
    },
    hint: 'Fixes matching target on day + period (room_code optional); solver chooses all remaining sections and slots automatically.',
  },
  require_room_code: {
    label: 'Restrict Section/Subject to Rooms (require_room_code)',
    defaultType: 'HARD',
    params: {
      kind: 'require_room_code',
      section: 'II CSE-A',
      allowed_rooms: ['NB-601', 'NB-602'],
    },
    hint: 'Restricts matching target strictly to allowed_rooms; remaining sections choose rooms automatically.',
  },
  ban_day: {
    label: 'Ban Entire Day (ban_day)',
    defaultType: 'HARD',
    params: {
      kind: 'ban_day',
      day: 'SAT',
      faculty_name: 'Dr. Faculty Name',
    },
    hint: 'Blocks all 8 periods on day (MON–SAT) for the targeted faculty_name, section, subject_code, year_level, or room_code.',
  },
};

export interface ConstraintItem {
  id: number;
  code: string;
  name: string;
  type: 'HARD' | 'SOFT';
  category: string;
  default_weight: number;
  weight: number;
  is_active: boolean;
  is_locked: boolean;
  is_custom: boolean;
  description: string;
  parameters: Record<string, any>;
}

export default function ConstraintsManagementPage() {
  const [constraints, setConstraints] = useState<ConstraintItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState<boolean>(false);

  // View Layout: 'grouped' (domain cards) | 'matrix' (compact table) | 'cards' (3-col cards)
  const [viewMode, setViewModeState] = useState<'grouped' | 'matrix' | 'cards'>('grouped');
  const [isClient, setIsClient] = useState(false);

  useEffect(() => {
    setIsClient(true);
    setViewModeState(getSavedState<'grouped' | 'matrix' | 'cards'>('vfstr_constraints_view_mode', 'view', 'grouped'));
    setSelectedDomainState(getSavedState('vfstr_constraints_domain', 'tab', 'ALL'));
  }, []);
  const setViewMode = (mode: 'grouped' | 'matrix' | 'cards') => {
    setViewModeState(mode);
    saveState('vfstr_constraints_view_mode', mode, 'view');
  };

  // Search & Filters
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedDomain, setSelectedDomainState] = useState<string>('ALL');
  const setSelectedDomain = (domain: string) => {
    setSelectedDomainState(domain);
    saveState('vfstr_constraints_domain', domain, 'tab');
  };

  const [strictnessFilter, setStrictnessFilter] = useState<'ALL' | 'HARD' | 'SOFT'>('ALL');
  const [lockFilter, setLockFilter] = useState<'ALL' | 'LOCKED' | 'UNLOCKED'>('ALL');
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'ACTIVE' | 'DISABLED'>('ALL');
  const [sortBy, setSortBy] = useState<'CODE' | 'NAME' | 'TYPE' | 'WEIGHT' | 'DOMAIN'>('CODE');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('asc');

  const toggleSort = (col: 'CODE' | 'NAME' | 'TYPE' | 'WEIGHT' | 'DOMAIN') => {
    if (sortBy === col) {
      setSortOrder((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(col);
      setSortOrder('asc');
    }
  };

  // Collapsible section state for grouped view (domainId -> boolean)
  const [collapsedSections, setCollapsedSections] = useState<Record<string, boolean>>({});
  const toggleSectionCollapse = (domainId: string) => {
    setCollapsedSections((prev) => ({ ...prev, [domainId]: !prev[domainId] }));
  };

  const collapseAllSections = () => {
    const next: Record<string, boolean> = {};
    DOMAIN_SECTIONS.forEach((d) => (next[d.id] = true));
    setCollapsedSections(next);
  };

  const expandAllSections = () => {
    setCollapsedSections({});
  };

  // Modals & Detailed Views
  const [editingItem, setEditingItem] = useState<ConstraintItem | null>(null);
  const [editParamsText, setEditParamsText] = useState<string>('{}');
  const [unlockConfirmItem, setUnlockConfirmItem] = useState<ConstraintItem | null>(null);
  const [showAddModal, setShowAddModal] = useState<boolean>(false);
  const [resetConfirmOpen, setResetConfirmOpen] = useState<boolean>(false);
  const [expandedDetailsCode, setExpandedDetailsCode] = useState<string | null>(null);

  // Slider debounce ref for smooth interaction
  const weightDebounceRef = useRef<{ [code: string]: NodeJS.Timeout }>({});

  const editModalRef = useFocusTrap<HTMLDivElement>({
    isOpen: Boolean(editingItem),
    onClose: () => setEditingItem(null),
  });
  const unlockModalRef = useFocusTrap<HTMLDivElement>({
    isOpen: Boolean(unlockConfirmItem),
    onClose: () => setUnlockConfirmItem(null),
  });
  const resetModalRef = useFocusTrap<HTMLDivElement>({
    isOpen: resetConfirmOpen,
    onClose: () => setResetConfirmOpen(false),
  });
  const addModalRef = useFocusTrap<HTMLFormElement>({
    isOpen: showAddModal,
    onClose: () => setShowAddModal(false),
  });

  useEffect(() => {
    const timers = weightDebounceRef.current;
    return () => {
      Object.values(timers).forEach((t) => clearTimeout(t));
    };
  }, []);

  // Form State for Add New Custom Rule
  const [newRuleKind, setNewRuleKind] = useState<string>('ban_slot');
  const [newRule, setNewRule] = useState({
    code: '',
    name: '',
    type: 'HARD' as 'HARD' | 'SOFT',
    category: 'TEMPORAL_LOCK',
    default_weight: 10000,
    weight: 10000,
    is_active: true,
    is_locked: false,
    description: '',
    parameters_json: JSON.stringify(CUSTOM_RULE_TEMPLATES.ban_slot.params, null, 2),
  });

  const showToast = (message: string, type: 'success' | 'error' | 'info' = 'success') => {
    if (type === 'error') {
      toast.error('Constraint Violation / Error', message);
    } else if (type === 'info') {
      toast.info('Rule Update', message);
    } else {
      toast.success('Rules Synchronized', message);
    }
  };

  const fetchConstraintsData = async () => {
    try {
      setLoading(true);
      setLoadError(null);
      const listRes = await constraintsApi.list();
      const listData = Array.isArray(listRes.data) ? listRes.data : [];
      setConstraints(listData);
    } catch (err: any) {
      console.error('Failed to fetch constraint rules:', err);
      const msg = err?.response?.data?.detail || 'Error loading constraints from database.';
      setLoadError(typeof msg === 'string' ? msg : 'Error loading constraints from database.');
      showToast('Error loading constraints from database.', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchConstraintsData();
  }, []);

  // Compute Enriched & Filtered Rules
  const enrichedConstraints = useMemo(() => {
    return constraints.map((c) => {
      const meta = getRuleMetadata(c.code, c.is_custom);
      return {
        ...c,
        meta,
      };
    });
  }, [constraints]);

  // Natural comparator for constraint codes (HC-01..HC-15, SC-01..SC-12, etc.)
  const compareConstraintCodes = (a: string, b: string): number => {
    const parseCode = (code: string) => {
      const m = code.match(/^([A-Za-z]+)-?(\d+)/);
      if (m) return { prefix: m[1].toUpperCase(), num: parseInt(m[2], 10) };
      return { prefix: code.toUpperCase(), num: 0 };
    };
    const pA = parseCode(a);
    const pB = parseCode(b);
    const prefixPriority: Record<string, number> = { HC: 1, SC: 2 };
    const prioA = prefixPriority[pA.prefix] ?? 99;
    const prioB = prefixPriority[pB.prefix] ?? 99;
    if (prioA !== prioB) return prioA - prioB;
    if (pA.prefix === pB.prefix && pA.num !== pB.num) return pA.num - pB.num;
    return a.localeCompare(b, undefined, { numeric: true });
  };

  // Filtered & Sorted Rules
  const filteredConstraints = useMemo(() => {
    const filtered = enrichedConstraints.filter((item) => {
      // Domain filter
      if (selectedDomain !== 'ALL') {
        const domainDef = DOMAIN_SECTIONS.find((d) => d.id === selectedDomain);
        if (domainDef && !domainDef.match(item.code, item.is_custom)) {
          return false;
        }
      }

      // Strictness Filter (HARD / SOFT)
      if (strictnessFilter === 'HARD' && item.type !== 'HARD') return false;
      if (strictnessFilter === 'SOFT' && item.type !== 'SOFT') return false;

      // Lock State Filter
      if (lockFilter === 'LOCKED' && !item.is_locked) return false;
      if (lockFilter === 'UNLOCKED' && item.is_locked) return false;

      // Active Status Filter
      if (statusFilter === 'ACTIVE' && !item.is_active) return false;
      if (statusFilter === 'DISABLED' && item.is_active) return false;

      // Search Query
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase().trim();
        const matchCode = (item.code || '').toLowerCase().includes(q);
        const matchName = (item.name || '').toLowerCase().includes(q);
        const matchType = (item.type || '').toLowerCase().includes(q);
        const matchFriendly = (item.meta?.friendlyName || '').toLowerCase().includes(q);
        const matchSummary = (item.meta?.shortSummary || '').toLowerCase().includes(q);
        const matchWhy = (item.meta?.whyItMatters || '').toLowerCase().includes(q);
        const matchDesc = (item.description || '').toLowerCase().includes(q);
        const matchCategory = (item.category || '').toLowerCase().includes(q);
        const matchCategoryLabel = (item.meta?.categoryLabel || '').toLowerCase().includes(q);
        const matchLock = (item.is_locked ? 'locked' : 'unlocked').includes(q);
        const matchStatus = (item.is_active ? 'active' : 'disabled').includes(q);
        const matchTags = (item.meta?.tags || []).some((t) => t.toLowerCase().includes(q));
        const matchParams = item.parameters ? JSON.stringify(item.parameters).toLowerCase().includes(q) : false;

        if (
          !matchCode &&
          !matchName &&
          !matchType &&
          !matchFriendly &&
          !matchSummary &&
          !matchWhy &&
          !matchDesc &&
          !matchCategory &&
          !matchCategoryLabel &&
          !matchLock &&
          !matchStatus &&
          !matchTags &&
          !matchParams
        ) {
          return false;
        }
      }

      return true;
    });

    // Apply Sorting
    return [...filtered].sort((a, b) => {
      let comparison = 0;
      switch (sortBy) {
        case 'CODE':
          comparison = compareConstraintCodes(a.code, b.code);
          break;
        case 'NAME':
          comparison = (a.meta?.friendlyName || a.name).localeCompare(b.meta?.friendlyName || b.name);
          break;
        case 'TYPE':
          comparison = a.type.localeCompare(b.type);
          if (comparison === 0) comparison = compareConstraintCodes(a.code, b.code);
          break;
        case 'WEIGHT':
          comparison = (a.weight ?? 0) - (b.weight ?? 0);
          if (comparison === 0) comparison = compareConstraintCodes(a.code, b.code);
          break;
        case 'DOMAIN':
          comparison = (a.meta?.categoryLabel || a.category || '').localeCompare(b.meta?.categoryLabel || b.category || '');
          if (comparison === 0) comparison = compareConstraintCodes(a.code, b.code);
          break;
        default:
          comparison = compareConstraintCodes(a.code, b.code);
      }
      return sortOrder === 'desc' ? -comparison : comparison;
    });
  }, [enrichedConstraints, selectedDomain, strictnessFilter, lockFilter, statusFilter, searchQuery, sortBy, sortOrder]);

  // Group filtered constraints by domain for the structured view
  const domainGroups = useMemo(() => {
    return DOMAIN_SECTIONS.map((domain) => {
      const itemsInDomain = filteredConstraints.filter((c) => domain.match(c.code, c.is_custom));
      const activeCount = itemsInDomain.filter((c) => c.is_active).length;
      return {
        ...domain,
        items: itemsInDomain,
        totalInDomain: itemsInDomain.length,
        activeCount,
      };
    }).filter((g) => g.items.length > 0);
  }, [filteredConstraints]);

  // Toggle Active Status
  const handleToggleActive = async (item: ConstraintItem) => {
    if (isNonRelaxableHardInvariant(item)) {
      showToast(
        `${item.code} is a mandatory institutional invariant (HC-01 to HC-15) and cannot be disabled.`,
        'info'
      );
      return;
    }
    if (item.is_locked) {
      setUnlockConfirmItem(item);
      return;
    }
    try {
      const updatedStatus = !item.is_active;
      await constraintsApi.update(item.code, {
        is_active: updatedStatus,
        override_lock: true,
      });
      setConstraints((prev) =>
        prev.map((c) => (c.code === item.code ? { ...c, is_active: updatedStatus } : c))
      );
      showToast(`Rule ${item.code} is now ${updatedStatus ? 'Active' : 'Disabled'}.`);
    } catch (err: any) {
      showToast(err.response?.data?.detail || 'Failed to update status', 'error');
    }
  };

  // Toggle Lock Status
  const handleToggleLock = async (item: ConstraintItem) => {
    if (isNonRelaxableHardInvariant(item) && item.is_locked) {
      showToast(
        `${item.code} is an immutable institutional hard invariant (HC-01 to HC-15) and cannot be unlocked.`,
        'info'
      );
      return;
    }
    if (item.is_locked) {
      setUnlockConfirmItem(item);
      return;
    }

    try {
      await constraintsApi.toggleLock(item.code, true, 'Institutional governance lock');
      setConstraints((prev) =>
        prev.map((c) => (c.code === item.code ? { ...c, is_locked: true } : c))
      );
      showToast(`Rule ${item.code} is now locked as an institutional invariant.`);
    } catch (err: any) {
      showToast(err.response?.data?.detail || 'Failed to lock constraint', 'error');
    }
  };

  const confirmUnlock = async () => {
    if (!unlockConfirmItem) return;
    try {
      await constraintsApi.toggleLock(unlockConfirmItem.code, false, 'User confirmed unlock override');
      setConstraints((prev) =>
        prev.map((c) => (c.code === unlockConfirmItem.code ? { ...c, is_locked: false } : c))
      );
      showToast(`Rule ${unlockConfirmItem.code} unlocked. Modifications are now permitted.`, 'info');
    } catch (err: any) {
      showToast(err.response?.data?.detail || 'Failed to unlock constraint', 'error');
    } finally {
      setUnlockConfirmItem(null);
    }
  };

  // Debounced Weight Slider Change (with rollback on error)
  const handleWeightChange = (item: ConstraintItem, newWeight: number) => {
    const previousWeight = item.weight;
    setConstraints((prev) =>
      prev.map((c) => (c.code === item.code ? { ...c, weight: newWeight } : c))
    );

    if (weightDebounceRef.current[item.code]) {
      clearTimeout(weightDebounceRef.current[item.code]);
    }

    weightDebounceRef.current[item.code] = setTimeout(async () => {
      try {
        await constraintsApi.update(item.code, {
          weight: newWeight,
          override_lock: !item.is_locked,
        });
      } catch (err: any) {
        setConstraints((prev) =>
          prev.map((c) => (c.code === item.code ? { ...c, weight: previousWeight } : c))
        );
        showToast(err.response?.data?.detail || 'Failed to update weight', 'error');
      }
    }, 300);
  };

  // Open Edit Modal
  const handleOpenEditModal = (item: ConstraintItem) => {
    setEditingItem({ ...item });
    setEditParamsText(JSON.stringify(item.parameters || {}, null, 2));
  };

  // Save Modal Edit
  const handleSaveModalEdit = async () => {
    if (!editingItem) return;

    let parsedParameters = {};
    try {
      parsedParameters = JSON.parse(editParamsText);
    } catch {
      showToast('Invalid JSON syntax in Parameters editor.', 'error');
      return;
    }

    try {
      setSaving(true);
      await constraintsApi.update(editingItem.code, {
        name: editingItem.name,
        type: editingItem.type,
        category: editingItem.category,
        weight: editingItem.weight,
        is_active: editingItem.is_active,
        description: editingItem.description,
        parameters: parsedParameters,
        override_lock: true,
      });
      showToast(`Saved changes for rule ${editingItem.code}.`);
      setEditingItem(null);
      fetchConstraintsData();
    } catch (err: any) {
      showToast(err.response?.data?.detail || 'Failed to save constraint changes', 'error');
    } finally {
      setSaving(false);
    }
  };

  // Add Custom Rule Submit
  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newRule.code || !newRule.name) {
      showToast('Rule code and name are required.', 'error');
      return;
    }

    let parsedParams = {};
    try {
      parsedParams = JSON.parse(newRule.parameters_json);
    } catch {
      showToast('Invalid JSON format in parameters payload.', 'error');
      return;
    }

    try {
      setSaving(true);
      await constraintsApi.create({
        code: newRule.code.trim().toUpperCase(),
        name: newRule.name.trim(),
        type: newRule.type,
        category: newRule.category,
        default_weight: newRule.default_weight,
        weight: newRule.weight,
        is_active: newRule.is_active,
        is_locked: newRule.is_locked,
        is_custom: true,
        description: newRule.description.trim(),
        parameters: parsedParams,
      });
      showToast(`Created custom rule ${newRule.code}.`);
      setShowAddModal(false);
      setNewRuleKind('ban_slot');
      setNewRule({
        code: '',
        name: '',
        type: 'HARD',
        category: 'TEMPORAL_LOCK',
        default_weight: 10000,
        weight: 10000,
        is_active: true,
        is_locked: false,
        description: '',
        parameters_json: JSON.stringify(CUSTOM_RULE_TEMPLATES.ban_slot.params, null, 2),
      });
      fetchConstraintsData();
    } catch (err: any) {
      showToast(err.response?.data?.detail || 'Failed to create rule', 'error');
    } finally {
      setSaving(false);
    }
  };

  // Delete Custom Rule
  const handleDeleteCustom = async (item: ConstraintItem) => {
    if (!confirm(`Are you sure you want to delete custom rule ${item.code}?`)) return;
    try {
      await constraintsApi.deleteCustom(item.code);
      showToast(`Deleted custom rule ${item.code}.`);
      fetchConstraintsData();
    } catch (err: any) {
      showToast(err.response?.data?.detail || 'Failed to delete rule', 'error');
    }
  };

  // Reset to Baseline
  const handleResetBaseline = async () => {
    try {
      setSaving(true);
      await constraintsApi.resetBaseline();
      showToast('Successfully synchronized all 64 institutional rules in PostgreSQL.');
      setResetConfirmOpen(false);
      fetchConstraintsData();
    } catch (err: any) {
      showToast(err.response?.data?.detail || 'Failed to reset baseline rules', 'error');
    } finally {
      setSaving(false);
    }
  };

  // Export JSON Configuration
  const handleExportJson = () => {
    const blob = new Blob([JSON.stringify(constraints, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const downloadAnchor = document.createElement('a');
    downloadAnchor.setAttribute('href', url);
    downloadAnchor.setAttribute('download', `vfstr_constraints_config_${new Date().toISOString().split('T')[0]}.json`);
    document.body.appendChild(downloadAnchor);
    downloadAnchor.click();
    downloadAnchor.remove();
    URL.revokeObjectURL(url);
    showToast('Exported constraints configuration.');
  };

  return (
    <div className="w-full space-y-4 font-sans text-foreground">
      {/* TOP HEADER: Compact & Action-Oriented */}
      <div className="bg-card px-4 py-3 rounded-2xl border border-border shadow-xs flex flex-col gap-2">
        <div>
          <div className="flex items-center gap-2 mb-0.5">
            <Link
              href="/settings"
              className="p-1 px-2 bg-muted hover:bg-muted/80 text-muted-foreground hover:text-foreground rounded-lg transition-colors inline-flex items-center gap-1.5 text-xs font-bold"
              title="Return to System Settings"
            >
              <ArrowLeft className="w-3 h-3" /> Settings
            </Link>
            <span className="text-muted-foreground">/</span>
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/70 border border-blue-200 dark:border-blue-800 text-blue-700 dark:text-blue-300 text-[11px] font-bold">
              <Shield className="w-3 h-3 text-blue-600 dark:text-blue-400" />
              VFSTR ACSE Institutional Governance
            </span>
          </div>

          <div className="flex items-center justify-between gap-3 flex-wrap">
            <h1 className="text-xl sm:text-2xl font-black tracking-tight text-foreground flex items-center gap-2">
              Rules &amp; Constraints Engine
            </h1>

            {/* Action Buttons */}
            <div className="flex items-center justify-end gap-2 flex-wrap">
              <button
                type="button"
                onClick={handleExportJson}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 bg-muted hover:bg-muted/80 text-foreground rounded-xl text-xs font-bold transition-colors active:scale-[0.98] shadow-xs cursor-pointer"
                title="Download full rules configuration as JSON"
              >
                <Download className="w-3.5 h-3.5 text-muted-foreground" />
                <span>Export JSON</span>
              </button>

              <button
                type="button"
                onClick={() => setResetConfirmOpen(true)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 bg-muted hover:bg-muted/80 text-foreground rounded-xl text-xs font-bold transition-colors active:scale-[0.98] shadow-xs cursor-pointer"
                title="Reset all 64 rules to factory baseline"
              >
                <RotateCcw className="w-3.5 h-3.5 text-amber-500" />
                <span>Reset Baseline</span>
              </button>

              <button
                type="button"
                onClick={() => setShowAddModal(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary hover:bg-primary-hover text-primary-foreground rounded-xl text-xs font-bold transition-colors active:scale-[0.98] shadow-xs cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Add Custom Rule</span>
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* FILTER, SEARCH & VIEW TOOLBAR */}
      <div className="bg-card border border-border rounded-2xl p-3 sm:p-3.5 shadow-xs space-y-3">
        {/* Row 1: Search & Secondary Filters */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          {/* Search Box */}
          <div className="relative flex-1 max-w-lg">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input
              type="text"
              aria-label="Search constraints"
              placeholder="Search by code (HC-01), rule name, what it does, or parameters..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full bg-background border border-border text-foreground pl-9 pr-8 py-2 rounded-xl text-xs sm:text-sm font-medium focus:outline-none focus:ring-2 focus:ring-primary transition-colors placeholder:text-muted-foreground"
            />
            {searchQuery && (
              <button
                type="button"
                aria-label="Clear search"
                onClick={() => setSearchQuery('')}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground p-0.5 cursor-pointer"
                title="Clear search"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          {/* Quick Dropdowns & Controls */}
          <div className="flex items-center gap-2 flex-wrap">
            {/* Strictness Filter */}
            <div className="flex items-center gap-1.5 bg-muted px-2.5 py-1.5 rounded-xl border border-border text-xs">
              <span className="text-muted-foreground font-bold">Type:</span>
              <select
                aria-label="Filter by constraint strictness"
                value={strictnessFilter}
                onChange={(e) => setStrictnessFilter(e.target.value as any)}
                className="bg-transparent text-foreground font-bold focus:outline-none cursor-pointer"
              >
                <option value="ALL">All Types</option>
                <option value="HARD">Strict Invariants (Hard)</option>
                <option value="SOFT">Flexible Goals (Soft)</option>
              </select>
            </div>

            {/* Lock Filter */}
            <div className="flex items-center gap-1.5 bg-muted px-2.5 py-1.5 rounded-xl border border-border text-xs">
              <span className="text-muted-foreground font-bold">Lock:</span>
              <select
                aria-label="Filter by lock state"
                value={lockFilter}
                onChange={(e) => setLockFilter(e.target.value as any)}
                className="bg-transparent text-foreground font-bold focus:outline-none cursor-pointer"
              >
                <option value="ALL">All States</option>
                <option value="LOCKED">Locked Only</option>
                <option value="UNLOCKED">Unlocked Only</option>
              </select>
            </div>

            {/* Status Filter */}
            <div className="flex items-center gap-1.5 bg-muted px-2.5 py-1.5 rounded-xl border border-border text-xs">
              <span className="text-muted-foreground font-bold">Status:</span>
              <select
                aria-label="Filter by active status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as any)}
                className="bg-transparent text-foreground font-bold focus:outline-none cursor-pointer"
              >
                <option value="ALL">All Status</option>
                <option value="ACTIVE">Active Only</option>
                <option value="DISABLED">Disabled Only</option>
              </select>
            </div>

            {/* Sort Control */}
            <div className="flex items-center gap-1.5 bg-muted px-2.5 py-1.5 rounded-xl border border-border text-xs">
              <span className="text-muted-foreground font-bold">Sort:</span>
              <select
                aria-label="Sort constraints"
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as any)}
                className="bg-transparent text-foreground font-bold focus:outline-none cursor-pointer"
              >
                <option value="CODE">Code (HC / SC)</option>
                <option value="NAME">Rule Name</option>
                <option value="TYPE">Strictness</option>
                <option value="WEIGHT">Weight</option>
                <option value="DOMAIN">Academic Domain</option>
              </select>
              <button
                type="button"
                aria-label={`Toggle sort direction (${sortOrder})`}
                onClick={() => setSortOrder((prev) => (prev === 'asc' ? 'desc' : 'asc'))}
                className="text-muted-foreground hover:text-primary p-0.5 rounded cursor-pointer transition-colors"
                title={`Sort Order: ${sortOrder.toUpperCase()} (Click to toggle)`}
              >
                {sortOrder === 'asc' ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
              </button>
            </div>

            {/* View Mode Toggle */}
            <div className="flex items-center bg-muted p-0.5 rounded-xl border border-border">
              <button
                type="button"
                onClick={() => setViewMode('grouped')}
                aria-pressed={viewMode === 'grouped'}
                className={`flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-bold transition-colors cursor-pointer ${
                  viewMode === 'grouped'
                    ? 'bg-card text-primary shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
                title="Structured Domain View (Organized by Academic Domain)"
              >
                <FolderTree className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Grouped</span>
              </button>

              <button
                type="button"
                onClick={() => setViewMode('matrix')}
                aria-pressed={viewMode === 'matrix'}
                className={`flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-bold transition-colors cursor-pointer ${
                  viewMode === 'matrix'
                    ? 'bg-card text-primary shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
                title="Dense Spreadsheet Table View"
              >
                <List className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Table</span>
              </button>

              <button
                type="button"
                onClick={() => setViewMode('cards')}
                aria-pressed={viewMode === 'cards'}
                className={`flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-bold transition-colors cursor-pointer ${
                  viewMode === 'cards'
                    ? 'bg-card text-primary shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
                title="Card Grid View"
              >
                <LayoutGrid className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Cards</span>
              </button>
            </div>

            {/* Refresh */}
            <button
              type="button"
              aria-label="Reload constraints from database"
              onClick={fetchConstraintsData}
              disabled={loading}
              className="p-1.5 bg-muted hover:bg-muted/80 text-muted-foreground hover:text-foreground rounded-xl transition-colors cursor-pointer disabled:opacity-50"
              title="Reload constraints from database"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {/* Row 2: Category / Domain Pills */}
        <div className="flex items-center gap-1.5 overflow-x-auto scrollbar-none pt-0.5">
          <button
            type="button"
            aria-pressed={selectedDomain === 'ALL'}
            onClick={() => setSelectedDomain('ALL')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold whitespace-nowrap transition-colors cursor-pointer shrink-0 ${
              selectedDomain === 'ALL'
                ? 'bg-foreground text-background shadow-xs'
                : 'bg-card text-muted-foreground border border-border hover:bg-muted hover:text-foreground'
            }`}
          >
            <span>All Domains</span>
            <span
              className={`text-[10px] px-1.5 py-0.2 rounded-full font-mono tabular-nums ${
                selectedDomain === 'ALL'
                  ? 'bg-background/20 text-background'
                  : 'bg-muted text-muted-foreground'
              }`}
            >
              {searchQuery ? filteredConstraints.length : constraints.length}
            </span>
          </button>

          {DOMAIN_SECTIONS.map((domain) => {
            const count = searchQuery
              ? filteredConstraints.filter((c) => domain.match(c.code, c.is_custom)).length
              : constraints.filter((c) => domain.match(c.code, c.is_custom)).length;
            if (count === 0 && domain.id === 'CUSTOM' && !searchQuery) return null;

            const isSelected = selectedDomain === domain.id;
            const theme = getDomainTheme(domain.id);
            return (
              <button
                type="button"
                aria-pressed={isSelected}
                key={domain.id}
                onClick={() => setSelectedDomain(domain.id)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold whitespace-nowrap transition-colors cursor-pointer shrink-0 ${
                  isSelected
                    ? 'bg-foreground text-background shadow-xs'
                    : 'bg-card text-muted-foreground border border-border hover:bg-muted hover:text-foreground'
                }`}
              >
                <span className={`w-1.5 h-1.5 rounded-full ${theme.dotBg}`} />
                <span>{domain.shortLabel}</span>
                <span
                  className={`text-[10px] px-1.5 py-0.2 rounded-full font-mono tabular-nums ${
                    isSelected
                      ? 'bg-background/20 text-background'
                      : 'bg-muted text-muted-foreground'
                  }`}
                >
                  {count}
                </span>
              </button>
            );
          })}

          {/* Quick Collapse/Expand All (Visible in Grouped View) */}
          {viewMode === 'grouped' && (
            <div className="ml-auto pl-2 flex items-center gap-1 shrink-0">
              <button
                type="button"
                onClick={expandAllSections}
                className="text-[11px] text-primary font-bold hover:underline cursor-pointer px-1.5 py-0.5"
              >
                Expand All
              </button>
              <span className="text-border">•</span>
              <button
                type="button"
                onClick={collapseAllSections}
                className="text-[11px] text-muted-foreground hover:text-foreground font-bold cursor-pointer px-1.5 py-0.5"
              >
                Collapse All
              </button>
            </div>
          )}
        </div>
      </div>

      {/* MATCH COUNT INDICATOR (When searching or filtering) */}
      {(searchQuery || selectedDomain !== 'ALL' || strictnessFilter !== 'ALL' || lockFilter !== 'ALL' || statusFilter !== 'ALL') && (
        <div className="flex items-center justify-between px-2 text-xs text-muted-foreground tabular-nums">
          <span>
            Showing <strong className="text-foreground">{filteredConstraints.length}</strong> of{' '}
            <strong>{constraints.length}</strong> rules
          </span>
          <button
            type="button"
            onClick={() => {
              setSearchQuery('');
              setSelectedDomain('ALL');
              setStrictnessFilter('ALL');
              setLockFilter('ALL');
              setStatusFilter('ALL');
            }}
            className="text-primary font-bold hover:underline cursor-pointer"
          >
            Reset All Filters
          </button>
        </div>
      )}

      {/* MAIN CONTENT AREA */}
      {loading && constraints.length === 0 ? (
        <div className="bg-card border border-border rounded-2xl p-12 text-center space-y-3 shadow-xs">
          <div className="inline-block w-8 h-8 border-3 border-primary border-t-transparent rounded-full animate-spin"></div>
          <p className="text-xs sm:text-sm text-muted-foreground font-bold">Loading institutional rules...</p>
        </div>
      ) : loadError && constraints.length === 0 ? (
        <div className="bg-card border border-rose-200 dark:border-rose-900/60 rounded-2xl p-10 text-center space-y-3 shadow-xs" role="alert">
          <AlertTriangle className="w-9 h-9 text-rose-500 mx-auto" />
          <h3 className="text-sm font-bold text-foreground">Unable to Load Constraints</h3>
          <p className="text-xs text-muted-foreground max-w-md mx-auto">{loadError}</p>
          <button
            type="button"
            onClick={fetchConstraintsData}
            className="inline-flex items-center gap-1.5 px-4 py-2 bg-primary hover:bg-primary-hover text-primary-foreground rounded-xl text-xs font-bold cursor-pointer transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Retry
          </button>
        </div>
      ) : constraints.length === 0 ? (
        /* Empty Database State with One-Click Seeder */
        <div className="bg-card border border-border rounded-2xl p-8 sm:p-12 text-center space-y-4 shadow-xs">
          <div className="w-14 h-14 bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 rounded-2xl mx-auto flex items-center justify-center">
            <Shield className="w-7 h-7" />
          </div>
          <h3 className="text-lg font-black text-foreground">Institutional Rules Database Is Ready</h3>
          <p className="text-xs sm:text-sm text-muted-foreground max-w-md mx-auto">
            No constraints are currently loaded in the database table. Populate all 64 official VFSTR ACSE rules (HC-01 to HC-15, SC-01 to SC-12, Quotas, Cadres, and Building rules) with one click.
          </p>
          <div className="pt-2">
            <button
              type="button"
              onClick={handleResetBaseline}
              disabled={loading}
              className="inline-flex items-center gap-2 px-5 py-2.5 bg-primary hover:bg-primary-hover text-primary-foreground rounded-xl text-xs sm:text-sm font-bold shadow-md cursor-pointer transition-colors active:scale-[0.98]"
            >
              <RotateCcw className="w-4 h-4" />
              Initialize 64 Institutional Rules
            </button>
          </div>
        </div>
      ) : filteredConstraints.length === 0 ? (
        <div className="bg-card border border-border rounded-2xl p-10 text-center space-y-3 shadow-xs">
          <Info className="w-9 h-9 text-muted-foreground mx-auto" />
          <h3 className="text-sm font-bold text-foreground">No Matching Constraints</h3>
          <p className="text-xs text-muted-foreground max-w-sm mx-auto">
            No rules match your current search query or filter selection.
          </p>
          <button
            type="button"
            onClick={() => {
              setSearchQuery('');
              setSelectedDomain('ALL');
              setStrictnessFilter('ALL');
              setLockFilter('ALL');
              setStatusFilter('ALL');
            }}
            className="text-xs text-primary font-bold hover:underline cursor-pointer"
          >
            Clear All Filters
          </button>
        </div>
      ) : viewMode === 'grouped' ? (
        /* ==============================================================
           1. STRUCTURED GROUPED VIEW (Recommended & Space Efficient)
           ============================================================== */
        <div className="space-y-4">
          {domainGroups.map((group) => {
            const isCollapsed = Boolean(collapsedSections[group.id]);
            const theme = getDomainTheme(group.id);

            return (
              <div
                key={group.id}
                className="bg-card border border-border rounded-2xl shadow-xs overflow-hidden transition-colors"
              >
                {/* Domain Section Header */}
                <button
                  type="button"
                  aria-expanded={!isCollapsed}
                  onClick={() => toggleSectionCollapse(group.id)}
                  className={`w-full text-left px-4 py-3 border-b border-border flex items-center justify-between gap-3 cursor-pointer select-none transition-colors ${theme.headerBg} hover:bg-muted/60`}
                >
                  <div className="flex items-center gap-3">
                    <div
                      className={`w-8 h-8 rounded-xl flex items-center justify-center border shadow-2xs shrink-0 ${theme.iconBg} ${theme.iconBorder} ${theme.iconText}`}
                    >
                      {renderDomainIcon(group.iconName, 'w-4 h-4')}
                    </div>

                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <h2 className="text-sm font-black text-foreground">
                          {group.label}
                        </h2>
                        <span
                          className={`text-[10px] font-bold px-2 py-0.5 rounded-full border tabular-nums ${theme.badgeBg} ${theme.badgeText} ${theme.badgeBorder}`}
                        >
                          {group.activeCount}/{group.totalInDomain} Active in Solver
                        </span>
                      </div>
                      <p className="text-[11px] text-muted-foreground mt-0.5 line-clamp-1">
                        {group.description}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded-md bg-muted text-muted-foreground border border-border tabular-nums">
                      {group.items.length} Rules
                    </span>
                    <span className="p-1 rounded-lg text-muted-foreground">
                      {isCollapsed ? <ChevronDown className="w-4 h-4" /> : <ChevronUp className="w-4 h-4" />}
                    </span>
                  </div>
                </button>

                {/* Domain Rule Items List */}
                {!isCollapsed && (
                  <div className="divide-y divide-slate-100 dark:divide-slate-800/70">
                    {group.items.map((item) => {
                      const isHard = item.type === 'HARD';
                      const isDetailsExpanded = expandedDetailsCode === item.code;
                      const paramPills = item.meta.formatParams
                        ? item.meta.formatParams(item.parameters || {})
                        : [];

                      return (
                        <div
                          key={item.code}
                          className={`p-3.5 sm:px-4 sm:py-3 transition-colors hover:bg-slate-50/70 dark:hover:bg-slate-800/30 ${
                            !item.is_active ? 'opacity-60 bg-slate-50/40 dark:bg-slate-900/40' : ''
                          }`}
                        >
                          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                            {/* Left: Status Toggle + Code + Human Titles & Explanations */}
                            <div className="flex items-start gap-3 min-w-0 flex-1">
                              {/* Active Switch */}
                              <button
                                type="button"
                                role="switch"
                                aria-checked={item.is_active}
                                aria-label={`Toggle ${item.code} active status`}
                                onClick={() => handleToggleActive(item)}
                                className={`relative inline-flex h-5 w-9 shrink-0 mt-0.5 rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                                  isNonRelaxableHardInvariant(item) ? 'cursor-not-allowed opacity-80' : 'cursor-pointer'
                                } ${
                                  item.is_active ? 'bg-emerald-600' : 'bg-slate-300 dark:bg-slate-700'
                                }`}
                                title={
                                  isNonRelaxableHardInvariant(item)
                                    ? 'Mandatory institutional invariant (always enforced).'
                                    : item.is_active
                                      ? 'Active in solver. Click to disable.'
                                      : 'Disabled in solver. Click to enable.'
                                }
                              >
                                <span
                                  className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow-2xs ring-0 transition-transform duration-200 ease-in-out ${
                                    item.is_active ? 'translate-x-4' : 'translate-x-0'
                                  }`}
                                />
                              </button>

                              {/* Lock Indicator */}
                              <button
                                type="button"
                                aria-label={item.is_locked ? `Unlock ${item.code}` : `Lock ${item.code}`}
                                onClick={() => handleToggleLock(item)}
                                className={`p-1 mt-0.5 rounded-lg border text-xs font-bold transition-colors shrink-0 ${
                                  isNonRelaxableHardInvariant(item) && item.is_locked ? 'cursor-not-allowed' : 'cursor-pointer'
                                } ${
                                  item.is_locked
                                    ? 'bg-amber-50 dark:bg-amber-950/60 border-amber-200 dark:border-amber-800/80 text-amber-700 dark:text-amber-300'
                                    : 'bg-muted border-border text-muted-foreground hover:text-foreground'
                                }`}
                                title={
                                  isNonRelaxableHardInvariant(item) && item.is_locked
                                    ? 'Immutable institutional hard invariant (HC-01 to HC-15).'
                                    : item.is_locked
                                      ? 'Institutional governance lock. Click to unlock.'
                                      : 'Unlocked rule. Click to lock.'
                                }
                              >
                                {item.is_locked ? (
                                  <Lock className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400" />
                                ) : (
                                  <Unlock className="w-3.5 h-3.5" />
                                )}
                              </button>

                              {/* Rule Code Badge */}
                              <span
                                className={`font-mono text-xs font-bold px-2.5 py-0.5 mt-0.5 rounded-lg border shrink-0 shadow-2xs ${
                                  isHard
                                    ? 'bg-rose-50/90 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200/80 dark:border-rose-900/60'
                                    : 'bg-indigo-50/90 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border-indigo-200/80 dark:border-indigo-900/60'
                                }`}
                              >
                                {item.code}
                              </span>

                              {/* Human-Understandable Content */}
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center gap-2 flex-wrap">
                                  {/* CRYSTAL-CLEAR HUMAN NAME */}
                                  <h3 className="font-bold text-slate-900 dark:text-white text-xs sm:text-sm">
                                    {item.meta.friendlyName}
                                  </h3>

                                  {/* Secondary Technical Name if different */}
                                  {item.meta.friendlyName !== item.name && (
                                    <span className="text-[10px] text-slate-500 dark:text-slate-400 font-mono hidden md:inline">
                                      ({item.name})
                                    </span>
                                  )}

                                  {/* Custom Badge */}
                                  {item.is_custom && (
                                    <span className="text-[9px] font-bold px-1.5 py-0.2 rounded-md bg-purple-50 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 border border-purple-200/80 dark:border-purple-900/50">
                                      CUSTOM
                                    </span>
                                  )}
                                </div>

                                {/* Plain-English Subtitle */}
                                <p className="text-xs text-slate-600 dark:text-slate-400 mt-0.5">
                                  {item.meta.plainDescription}
                                </p>

                                {/* Formatted Parameter Pills & Tags */}
                                <div className="flex items-center gap-1.5 flex-wrap mt-1.5">
                                  {paramPills.map((pill, idx) => (
                                    <span
                                      key={idx}
                                      className="text-[10px] font-medium bg-slate-50 dark:bg-slate-800/80 text-slate-700 dark:text-slate-300 px-2 py-0.5 rounded-md border border-slate-200/80 dark:border-slate-700/70"
                                    >
                                      <span className="text-slate-500 dark:text-slate-400 font-normal">{pill.label}:</span>{' '}
                                      <strong>{pill.value}</strong>
                                    </span>
                                  ))}

                                  {/* Real-World Impact Toggle */}
                                  <button
                                    type="button"
                                    onClick={() => setExpandedDetailsCode(isDetailsExpanded ? null : item.code)}
                                    className="text-[10px] text-blue-600 dark:text-blue-400 font-bold hover:underline flex items-center gap-0.5 cursor-pointer ml-1"
                                    title="View real-world campus impact"
                                  >
                                    <Info className="w-3 h-3" />
                                    <span>{isDetailsExpanded ? 'Hide info' : 'Why it matters'}</span>
                                  </button>
                                </div>

                                {/* Expanded "Why It Matters" Callout */}
                                {isDetailsExpanded && (
                                  <div className="mt-2.5 p-3 rounded-xl bg-slate-50/90 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-700/80 text-xs text-slate-700 dark:text-slate-300 shadow-2xs animate-in fade-in duration-200">
                                    <div className="font-bold flex items-center gap-1.5 text-blue-700 dark:text-blue-300 mb-1">
                                      <Shield className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
                                      <span>Institutional Impact &amp; Purpose:</span>
                                    </div>
                                    <p className="text-[11px] leading-relaxed text-slate-600 dark:text-slate-300">
                                      {item.meta.whyItMatters}
                                    </p>
                                  </div>
                                )}
                              </div>
                            </div>

                            {/* Right: Type Badge + Weight Slider + Edit Actions */}
                            <div className="flex items-center justify-between sm:justify-end gap-3 shrink-0 pt-2 sm:pt-0 border-t sm:border-t-0 border-slate-100 dark:border-slate-800">
                              {/* Type Badge */}
                              <span
                                className={`text-[10px] font-bold px-2.5 py-0.5 rounded-full uppercase tracking-wider border shrink-0 ${
                                  isHard
                                    ? 'bg-rose-50/90 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-200/80 dark:border-rose-900/50'
                                    : 'bg-indigo-50/90 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border-indigo-200/80 dark:border-indigo-900/50'
                                }`}
                              >
                                {isHard ? 'Strict Invariant' : 'Flexible Goal'}
                              </span>

                              {/* Weight Control */}
                              <div className="w-36 text-right">
                                {isHard ? (
                                  <span className="inline-flex items-center gap-1 font-mono text-[11px] font-bold text-rose-700 dark:text-rose-300 bg-rose-50/90 dark:bg-rose-950/50 border border-rose-200/70 dark:border-rose-900/50 px-2 py-0.5 rounded-lg">
                                    <ShieldAlert className="w-3 h-3 text-rose-500" />
                                    Strict
                                  </span>
                                ) : (
                                  <div className="inline-flex items-center gap-2">
                                    <input
                                      type="range"
                                      aria-label={`Penalty weight for ${item.code}`}
                                      min="0"
                                      max="100"
                                      step="5"
                                      value={item.weight}
                                      disabled={item.is_locked}
                                      onChange={(e) => handleWeightChange(item, parseInt(e.target.value))}
                                      className="w-20 sm:w-24 h-1.5 bg-slate-200 dark:bg-slate-700 rounded-lg appearance-none cursor-pointer accent-indigo-600 dark:accent-indigo-400 disabled:opacity-40"
                                      title={`Penalty weight: ${item.weight}. Drag to adjust.`}
                                    />
                                    <span className="font-mono tabular-nums text-xs font-bold px-1.5 py-0.2 rounded bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border border-indigo-200/70 dark:border-indigo-900/50 min-w-7 text-center">
                                      {item.weight}
                                    </span>
                                  </div>
                                )}
                              </div>

                              {/* Action Buttons */}
                              <div className="flex items-center gap-1">
                                <button
                                  type="button"
                                  aria-label={`Edit ${item.code}`}
                                  onClick={() => handleOpenEditModal(item)}
                                  className="p-1.5 bg-muted hover:bg-muted/80 text-foreground rounded-lg transition-colors cursor-pointer"
                                  title="Edit rule details"
                                >
                                  <Edit3 className="w-3.5 h-3.5" />
                                </button>

                                {item.is_custom && (
                                  <button
                                    type="button"
                                    aria-label={`Delete custom rule ${item.code}`}
                                    onClick={() => handleDeleteCustom(item)}
                                    className="p-1.5 bg-rose-50 hover:bg-rose-100 dark:bg-rose-950/60 dark:hover:bg-rose-900/60 text-rose-600 dark:text-rose-400 rounded-lg transition-colors cursor-pointer"
                                    title="Delete custom rule"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                  </button>
                                )}
                              </div>
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      ) : viewMode === 'matrix' ? (
        /* ==============================================================
           2. COMPACT MATRIX TABLE VIEW (Spreadsheet Density)
           ============================================================== */
        <div className="bg-card border border-border rounded-2xl shadow-xs overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/60 text-muted-foreground font-bold uppercase text-[10px] tracking-wider select-none">
                  <th className="py-2.5 px-3">Status</th>
                  <th
                    aria-sort={sortBy === 'CODE' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                    className="py-0 px-0"
                  >
                    <button
                      type="button"
                      onClick={() => toggleSort('CODE')}
                      className="w-full py-2.5 px-3 flex items-center gap-1 cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors uppercase text-left"
                      title="Sort by Rule Code (HC/SC)"
                    >
                      <span>Code</span>
                      {sortBy === 'CODE' ? (
                        sortOrder === 'asc' ? <ChevronUp className="w-3 h-3 text-blue-600" /> : <ChevronDown className="w-3 h-3 text-blue-600" />
                      ) : (
                        <ArrowUpDown className="w-3 h-3 opacity-30 hover:opacity-100" />
                      )}
                    </button>
                  </th>
                  <th
                    aria-sort={sortBy === 'NAME' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                    className="py-0 px-0"
                  >
                    <button
                      type="button"
                      onClick={() => toggleSort('NAME')}
                      className="w-full py-2.5 px-3 flex items-center gap-1 cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors uppercase text-left"
                      title="Sort by Rule Name"
                    >
                      <span>Rule Name &amp; Real-World Meaning</span>
                      {sortBy === 'NAME' ? (
                        sortOrder === 'asc' ? <ChevronUp className="w-3 h-3 text-blue-600" /> : <ChevronDown className="w-3 h-3 text-blue-600" />
                      ) : (
                        <ArrowUpDown className="w-3 h-3 opacity-30 hover:opacity-100" />
                      )}
                    </button>
                  </th>
                  <th
                    aria-sort={sortBy === 'TYPE' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                    className="py-0 px-0"
                  >
                    <button
                      type="button"
                      onClick={() => toggleSort('TYPE')}
                      className="w-full py-2.5 px-2.5 flex items-center gap-1 cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors uppercase text-left"
                      title="Sort by Strictness (Hard vs Soft)"
                    >
                      <span>Strictness</span>
                      {sortBy === 'TYPE' ? (
                        sortOrder === 'asc' ? <ChevronUp className="w-3 h-3 text-blue-600" /> : <ChevronDown className="w-3 h-3 text-blue-600" />
                      ) : (
                        <ArrowUpDown className="w-3 h-3 opacity-30 hover:opacity-100" />
                      )}
                    </button>
                  </th>
                  <th
                    aria-sort={sortBy === 'DOMAIN' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                    className="py-0 px-0"
                  >
                    <button
                      type="button"
                      onClick={() => toggleSort('DOMAIN')}
                      className="w-full py-2.5 px-3 flex items-center gap-1 cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors uppercase text-left"
                      title="Sort by Academic Domain"
                    >
                      <span>Domain</span>
                      {sortBy === 'DOMAIN' ? (
                        sortOrder === 'asc' ? <ChevronUp className="w-3 h-3 text-blue-600" /> : <ChevronDown className="w-3 h-3 text-blue-600" />
                      ) : (
                        <ArrowUpDown className="w-3 h-3 opacity-30 hover:opacity-100" />
                      )}
                    </button>
                  </th>
                  <th
                    aria-sort={sortBy === 'WEIGHT' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                    className="py-0 px-0 text-center"
                  >
                    <button
                      type="button"
                      onClick={() => toggleSort('WEIGHT')}
                      className="w-full py-2.5 px-3 flex items-center justify-center gap-1 cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors uppercase"
                      title="Sort by Weight / Priority"
                    >
                      <span>Weight</span>
                      {sortBy === 'WEIGHT' ? (
                        sortOrder === 'asc' ? <ChevronUp className="w-3 h-3 text-blue-600" /> : <ChevronDown className="w-3 h-3 text-blue-600" />
                      ) : (
                        <ArrowUpDown className="w-3 h-3 opacity-30 hover:opacity-100" />
                      )}
                    </button>
                  </th>
                  <th className="py-2.5 px-2.5 text-center">Lock</th>
                  <th className="py-2.5 px-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60 font-medium">
                {filteredConstraints.map((item) => {
                  const isHard = item.type === 'HARD';
                  const dTheme = getDomainTheme(item.meta.domainId);
                  const paramPills = item.meta.formatParams
                    ? item.meta.formatParams(item.parameters || {})
                    : [];

                  return (
                    <tr
                      key={item.code}
                      className={`hover:bg-slate-50/80 dark:hover:bg-slate-800/40 transition-colors ${
                        !item.is_active ? 'opacity-50' : ''
                      }`}
                    >
                      {/* Active Status Toggle */}
                      <td className="py-2 px-3 align-middle whitespace-nowrap">
                        <button
                          type="button"
                          role="switch"
                          aria-checked={item.is_active}
                          aria-label={`Toggle ${item.code} active status`}
                          onClick={() => handleToggleActive(item)}
                          className={`relative inline-flex h-4 w-7 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                            item.is_active ? 'bg-emerald-600' : 'bg-slate-300 dark:bg-slate-700'
                          }`}
                          title={item.is_active ? 'Active' : 'Disabled'}
                        >
                          <span
                            className={`pointer-events-none inline-block h-3 w-3 transform rounded-full bg-white shadow-2xs ring-0 transition-transform duration-200 ease-in-out ${
                              item.is_active ? 'translate-x-3' : 'translate-x-0'
                            }`}
                          />
                        </button>
                      </td>

                      {/* Code */}
                      <td className="py-2 px-3 align-middle whitespace-nowrap">
                        <span
                          className={`font-mono text-xs font-bold px-2 py-0.5 rounded-lg border ${
                            isHard
                              ? 'bg-rose-50/90 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200/80 dark:border-rose-900/60'
                              : 'bg-indigo-50/90 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border-indigo-200/80 dark:border-indigo-900/60'
                          }`}
                        >
                          {item.code}
                        </span>
                      </td>

                      {/* Friendly Name & Description */}
                      <td className="py-2 px-3 align-middle">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-bold text-slate-900 dark:text-white text-xs">
                            {item.meta.friendlyName}
                          </span>
                          {paramPills.map((pill, idx) => (
                            <span
                              key={idx}
                              className="text-[9px] font-medium bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-400 px-1.5 py-0.2 rounded border border-slate-200/80 dark:border-slate-700"
                            >
                              {pill.label}: <strong>{pill.value}</strong>
                            </span>
                          ))}
                        </div>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400 line-clamp-1 mt-0.5">
                          {item.meta.plainDescription}
                        </p>
                      </td>

                      {/* Strictness Type */}
                      <td className="py-2 px-2.5 align-middle whitespace-nowrap">
                        <span
                          className={`text-[9px] font-bold px-2 py-0.5 rounded-full uppercase tracking-wider border ${
                            isHard
                              ? 'bg-rose-50/90 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-200/80 dark:border-rose-900/50'
                              : 'bg-indigo-50/90 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border-indigo-200/80 dark:border-indigo-900/50'
                          }`}
                        >
                          {isHard ? 'Hard' : 'Soft'}
                        </span>
                      </td>

                      {/* Domain */}
                      <td className="py-2 px-3 align-middle whitespace-nowrap">
                        <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${dTheme.badgeBg} ${dTheme.badgeText} ${dTheme.badgeBorder}`}>
                          {item.meta.categoryLabel}
                        </span>
                      </td>

                      {/* Weight Control */}
                      <td className="py-2 px-3 align-middle whitespace-nowrap text-center">
                        {isHard ? (
                          <span className="inline-flex items-center gap-1 font-mono text-[10px] font-bold text-rose-700 dark:text-rose-300 bg-rose-50/90 dark:bg-rose-950/50 border border-rose-200/70 dark:border-rose-900/50 px-2 py-0.5 rounded-md">
                            <ShieldAlert className="w-2.5 h-2.5 text-rose-500" />
                            Strict
                          </span>
                        ) : (
                          <div className="inline-flex items-center gap-1.5">
                            <input
                              type="range"
                              aria-label={`Penalty weight for ${item.code}`}
                              min="0"
                              max="100"
                              step="5"
                              value={item.weight}
                              disabled={item.is_locked}
                              onChange={(e) => handleWeightChange(item, parseInt(e.target.value))}
                              className="w-16 h-1.5 bg-slate-200 dark:bg-slate-700 rounded-lg appearance-none cursor-pointer accent-indigo-600 dark:accent-indigo-400 disabled:opacity-40"
                            />
                            <span className="font-mono text-xs font-bold px-1.5 py-0.2 rounded bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border border-indigo-200/70 dark:border-indigo-900/50 min-w-6 text-center">
                              {item.weight}
                            </span>
                          </div>
                        )}
                      </td>

                      {/* Lock */}
                      <td className="py-2 px-2.5 align-middle whitespace-nowrap text-center">
                        <button
                          type="button"
                          aria-label={item.is_locked ? `Unlock ${item.code}` : `Lock ${item.code}`}
                          onClick={() => handleToggleLock(item)}
                          className={`p-1 rounded-lg border text-xs font-bold transition-all inline-flex items-center ${
                            isNonRelaxableHardInvariant(item) && item.is_locked ? 'cursor-not-allowed' : 'cursor-pointer'
                          } ${
                            item.is_locked
                              ? 'bg-amber-50 dark:bg-amber-950/60 border-amber-200 dark:border-amber-800/80 text-amber-700 dark:text-amber-300'
                              : 'bg-slate-100 dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200'
                          }`}
                          title={
                            isNonRelaxableHardInvariant(item) && item.is_locked
                              ? 'Immutable institutional invariant'
                              : item.is_locked
                                ? 'Locked'
                                : 'Unlocked'
                          }
                        >
                          {item.is_locked ? <Lock className="w-3 h-3 text-amber-600 dark:text-amber-400" /> : <Unlock className="w-3 h-3" />}
                        </button>
                      </td>

                      {/* Actions */}
                      <td className="py-2 px-3 align-middle whitespace-nowrap text-right">
                        <div className="flex items-center justify-end gap-1">
                          <button
                            type="button"
                            aria-label={`Edit ${item.code}`}
                            onClick={() => handleOpenEditModal(item)}
                            className="p-1 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 rounded-lg cursor-pointer"
                            title="Edit"
                          >
                            <Edit3 className="w-3.5 h-3.5" />
                          </button>
                          {item.is_custom && (
                            <button
                              type="button"
                              aria-label={`Delete custom rule ${item.code}`}
                              onClick={() => handleDeleteCustom(item)}
                              className="p-1 bg-rose-50 hover:bg-rose-100 dark:bg-rose-950/60 dark:hover:bg-rose-900/60 text-rose-600 dark:text-rose-400 rounded-lg cursor-pointer"
                              title="Delete"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        /* ==============================================================
           3. EXPANDED CARDS GRID VIEW
           ============================================================== */
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {filteredConstraints.map((item) => {
            const isHard = item.type === 'HARD';
            const dTheme = getDomainTheme(item.meta.domainId);
            const paramPills = item.meta.formatParams
              ? item.meta.formatParams(item.parameters || {})
              : [];

            return (
              <div
                key={item.code}
                className={`bg-card rounded-2xl border transition-colors duration-200 flex flex-col justify-between p-4 shadow-2xs hover:shadow-xs relative overflow-hidden group ${
                  !item.is_active
                    ? 'border-slate-200 dark:border-slate-800 opacity-60'
                    : isHard
                    ? 'border-rose-200/80 dark:border-rose-900/40 hover:border-rose-300 dark:hover:border-rose-800'
                    : 'border-indigo-200/80 dark:border-indigo-900/40 hover:border-indigo-300 dark:hover:border-indigo-800'
                }`}
              >
                {/* Subtle Ambient Corner Glow */}
                <div
                  className={`absolute top-0 right-0 w-24 h-24 bg-gradient-to-bl ${
                    isHard ? 'from-rose-500/10' : 'from-indigo-500/10'
                  } to-transparent rounded-bl-full pointer-events-none`}
                />

                <div className="space-y-2 z-10">
                  {/* Card Header Badges */}
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span
                        className={`font-mono text-xs font-bold px-2 py-0.5 rounded-lg border ${
                          isHard
                            ? 'bg-rose-50/90 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200/80 dark:border-rose-900/60'
                            : 'bg-indigo-50/90 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border-indigo-200/80 dark:border-indigo-900/60'
                        }`}
                      >
                        {item.code}
                      </span>

                      <span
                        className={`text-[9px] font-bold px-2 py-0.5 rounded-full uppercase tracking-wider border ${
                          isHard
                            ? 'bg-rose-50/90 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-200/80 dark:border-rose-900/50'
                            : 'bg-indigo-50/90 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border-indigo-200/80 dark:border-indigo-900/50'
                        }`}
                      >
                        {isHard ? 'Strict' : 'Flexible'}
                      </span>

                      <span
                        className={`text-[9px] font-bold px-2 py-0.5 rounded-full border ${dTheme.badgeBg} ${dTheme.badgeText} ${dTheme.badgeBorder}`}
                      >
                        {item.meta.categoryLabel}
                      </span>
                    </div>

                    {/* Lock */}
                    <button
                      type="button"
                      aria-label={item.is_locked ? `Unlock ${item.code}` : `Lock ${item.code}`}
                      onClick={() => handleToggleLock(item)}
                      className={`p-1 rounded-lg border text-xs font-bold transition-all ${
                        isNonRelaxableHardInvariant(item) && item.is_locked ? 'cursor-not-allowed' : 'cursor-pointer'
                      } ${
                        item.is_locked
                          ? 'bg-amber-50 dark:bg-amber-950/60 border-amber-200 dark:border-amber-800/80 text-amber-700 dark:text-amber-300'
                          : 'bg-slate-100 dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-500 dark:text-slate-400 hover:bg-slate-200 dark:hover:bg-slate-700'
                      }`}
                    >
                      {item.is_locked ? <Lock className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400" /> : <Unlock className="w-3.5 h-3.5" />}
                    </button>
                  </div>

                  {/* Title & Description */}
                  <div>
                    <h3 className="text-sm font-black text-slate-900 dark:text-white leading-snug">
                      {item.meta.friendlyName}
                    </h3>
                    <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 line-clamp-2 leading-relaxed">
                      {item.meta.plainDescription}
                    </p>
                  </div>

                  {/* Parameter Tags */}
                  {paramPills.length > 0 && (
                    <div className="flex items-center gap-1 flex-wrap pt-1">
                      {paramPills.map((pill, idx) => (
                        <span
                          key={idx}
                          className="text-[9px] font-medium bg-slate-50 dark:bg-slate-800/80 text-slate-600 dark:text-slate-400 px-1.5 py-0.5 rounded-md border border-slate-200/80 dark:border-slate-700"
                        >
                          {pill.label}: <strong>{pill.value}</strong>
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                {/* Card Footer: Weight Slider & Active Toggle */}
                <div className="mt-3 pt-2.5 border-t border-slate-100 dark:border-slate-800 space-y-2 z-10">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-slate-500 font-bold">Weight:</span>
                    {isHard ? (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] font-bold text-rose-700 dark:text-rose-300 bg-rose-50/90 dark:bg-rose-950/50 border border-rose-200/70 dark:border-rose-900/50 px-2 py-0.5 rounded-lg">
                        <ShieldAlert className="w-3 h-3 text-rose-500" />
                        Strict Invariant
                      </span>
                    ) : (
                      <div className="flex items-center gap-1.5">
                        <input
                          type="range"
                          aria-label={`Penalty weight for ${item.code}`}
                          min="0"
                          max="100"
                          step="5"
                          value={item.weight}
                          disabled={item.is_locked}
                          onChange={(e) => handleWeightChange(item, parseInt(e.target.value))}
                          className="w-20 h-1.5 bg-slate-200 dark:bg-slate-700 rounded-lg appearance-none cursor-pointer accent-indigo-600 dark:accent-indigo-400 disabled:opacity-40"
                        />
                        <span className="font-mono text-xs font-bold px-1.5 py-0.2 rounded bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border border-indigo-200/70 dark:border-indigo-900/50 min-w-7 text-center">
                          {item.weight}
                        </span>
                      </div>
                    )}
                  </div>

                  <div className="flex items-center justify-between pt-1">
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        role="switch"
                        aria-checked={item.is_active}
                        aria-label={`Toggle ${item.code} active status`}
                        onClick={() => handleToggleActive(item)}
                        className={`relative inline-flex h-4 w-7 shrink-0 rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                          isNonRelaxableHardInvariant(item) ? 'cursor-not-allowed opacity-80' : 'cursor-pointer'
                        } ${
                          item.is_active ? 'bg-emerald-600' : 'bg-slate-300 dark:bg-slate-700'
                        }`}
                      >
                        <span
                          className={`pointer-events-none inline-block h-3 w-3 transform rounded-full bg-white shadow-2xs ring-0 transition-transform duration-200 ease-in-out ${
                            item.is_active ? 'translate-x-3' : 'translate-x-0'
                          }`}
                        />
                      </button>
                      <span className="text-[11px] font-bold text-muted-foreground">
                        {item.is_active ? 'Active' : 'Disabled'}
                      </span>
                    </div>

                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        aria-label={`Edit ${item.code}`}
                        onClick={() => handleOpenEditModal(item)}
                        className="p-1 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 rounded-lg cursor-pointer"
                        title="Edit"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                      </button>
                      {item.is_custom && (
                        <button
                          type="button"
                          aria-label={`Delete custom rule ${item.code}`}
                          onClick={() => handleDeleteCustom(item)}
                          className="p-1 bg-rose-50 hover:bg-rose-100 dark:bg-rose-950/60 dark:hover:bg-rose-900/60 text-rose-600 dark:text-rose-400 rounded-lg cursor-pointer"
                          title="Delete"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* EDIT CONSTRAINT MODAL */}
      {editingItem && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="edit-constraint-title"
          className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <div
            ref={editModalRef}
            className="bg-card border border-border rounded-2xl p-5 max-w-xl w-full max-h-[90vh] overflow-y-auto shadow-2xl space-y-4 animate-in fade-in zoom-in-95 duration-200"
          >
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div className="flex items-center gap-2">
                <span
                  className={`font-mono text-xs font-bold px-2.5 py-1 rounded-xl border shadow-2xs ${
                    editingItem.type === 'HARD'
                      ? 'bg-rose-50/90 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200/80 dark:border-rose-900/60'
                      : 'bg-indigo-50/90 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border-indigo-200/80 dark:border-indigo-900/60'
                  }`}
                >
                  {editingItem.code}
                </span>
                <div>
                  <h3 id="edit-constraint-title" className="font-black text-sm text-foreground">Edit Rule Specifications</h3>
                  <span className="text-[11px] text-muted-foreground font-medium">Configure weights, parameter payloads, and active status</span>
                </div>
              </div>
              <button
                type="button"
                aria-label="Close edit rule modal"
                onClick={() => setEditingItem(null)}
                className="text-muted-foreground hover:text-foreground p-1 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3 text-xs">
              <div>
                <label htmlFor="edit-rule-name" className="block font-bold text-foreground mb-1">Rule Name</label>
                <input
                  id="edit-rule-name"
                  type="text"
                  value={editingItem.name}
                  onChange={(e) => setEditingItem({ ...editingItem, name: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background text-foreground font-bold"
                />
              </div>

              <div>
                <label htmlFor="edit-rule-desc" className="block font-bold text-foreground mb-1">Description / Purpose</label>
                <textarea
                  id="edit-rule-desc"
                  rows={2}
                  value={editingItem.description}
                  onChange={(e) => setEditingItem({ ...editingItem, description: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background text-foreground font-medium"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="edit-rule-weight" className="block font-bold text-foreground mb-1">
                    Penalty Weight {editingItem.type === 'HARD' ? '(Fixed Strict)' : ''}
                  </label>
                  <input
                    id="edit-rule-weight"
                    type="number"
                    disabled={editingItem.type === 'HARD'}
                    value={editingItem.weight}
                    onChange={(e) => setEditingItem({ ...editingItem, weight: parseInt(e.target.value) || 0 })}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background text-foreground font-bold disabled:opacity-50"
                  />
                </div>

                <div>
                  <label htmlFor="edit-rule-category" className="block font-bold text-foreground mb-1">Category Code</label>
                  <input
                    id="edit-rule-category"
                    type="text"
                    value={editingItem.category}
                    onChange={(e) => setEditingItem({ ...editingItem, category: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background text-foreground font-bold"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3 items-center pt-0.5">
                {editingItem.is_custom && (
                  <div>
                    <label htmlFor="edit-rule-type" className="block font-bold text-foreground mb-1">Constraint Strictness</label>
                    <select
                      id="edit-rule-type"
                      value={editingItem.type}
                      onChange={(e) => {
                        const nextType = e.target.value as 'HARD' | 'SOFT';
                        setEditingItem({
                          ...editingItem,
                          type: nextType,
                          weight: nextType === 'HARD' ? 10000 : Math.min(100, Math.max(5, editingItem.weight || 50)),
                        });
                      }}
                      className="w-full px-3 py-2 rounded-xl border border-border bg-background font-bold text-foreground cursor-pointer"
                    >
                      <option value="HARD">HARD (Zero-Tolerance)</option>
                      <option value="SOFT">SOFT (Weighted Goal)</option>
                    </select>
                  </div>
                )}

                <div className={editingItem.is_custom ? 'pt-5' : 'col-span-2'}>
                  <label className="flex items-center gap-2.5 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={editingItem.is_active}
                      disabled={isNonRelaxableHardInvariant(editingItem)}
                      onChange={(e) => setEditingItem({ ...editingItem, is_active: e.target.checked })}
                      className="h-4 w-4 rounded border-border accent-emerald-600 disabled:opacity-50"
                    />
                    <span className="font-bold text-foreground">
                      Active in Solver {isNonRelaxableHardInvariant(editingItem) ? '(Mandatory Hard Invariant)' : ''}
                    </span>
                  </label>
                </div>
              </div>

              <div>
                <label htmlFor="edit-rule-params" className="block font-bold text-foreground mb-1 flex items-center justify-between">
                  <span>Parameters (JSON Format)</span>
                  <span className="text-[10px] text-muted-foreground font-normal">
                    {editingItem.is_custom
                      ? 'Supported kinds: ban_slot, prefer_slot, ban_faculty_slot, require_room_type, minimum_room_capacity, faculty_allowed_sections, pin_slot, require_room_code, ban_day'
                      : 'Valid JSON dictionary required'}
                  </span>
                </label>
                <textarea
                  id="edit-rule-params"
                  rows={4}
                  value={editParamsText}
                  onChange={(e) => setEditParamsText(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background text-foreground font-mono text-[11px]"
                />
              </div>
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-border">
              <button
                type="button"
                onClick={() => setEditingItem(null)}
                className="px-3.5 py-1.5 bg-muted text-foreground font-bold rounded-xl text-xs hover:bg-muted/80 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={handleSaveModalEdit}
                className="px-4 py-1.5 bg-primary hover:bg-primary-hover text-primary-foreground font-bold rounded-xl text-xs shadow-xs cursor-pointer transition-colors active:scale-[0.98]"
              >
                {saving ? 'Saving...' : 'Save Changes'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* UNLOCK CONFIRMATION MODAL */}
      {unlockConfirmItem && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="unlock-constraint-title"
          className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <div
            ref={unlockModalRef}
            className="bg-card border border-border rounded-2xl p-5 max-w-md w-full shadow-2xl space-y-3.5 animate-in fade-in zoom-in-95 duration-200"
          >
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 bg-amber-50 dark:bg-amber-950/60 text-amber-600 dark:text-amber-400 border border-amber-200/80 dark:border-amber-900/60 rounded-xl flex items-center justify-center shrink-0">
                <Lock className="w-5 h-5" />
              </div>
              <div>
                <h3 id="unlock-constraint-title" className="font-black text-sm text-foreground">Unlock Institutional Rule?</h3>
                <span className="font-mono text-xs font-bold text-amber-600 dark:text-amber-400">{unlockConfirmItem.code}</span>
              </div>
            </div>

            <p className="text-xs text-muted-foreground leading-relaxed">
              <strong>{getRuleMetadata(unlockConfirmItem.code).friendlyName}</strong> is currently protected as a locked institutional invariant. Unlocking allows modifying its penalty weight and active status in the solver.
            </p>

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setUnlockConfirmItem(null)}
                className="px-3.5 py-1.5 bg-muted text-foreground font-bold rounded-xl text-xs hover:bg-muted/80 cursor-pointer"
              >
                Keep Locked
              </button>
              <button
                type="button"
                onClick={confirmUnlock}
                className="px-4 py-1.5 bg-amber-600 hover:bg-amber-700 text-white font-bold rounded-xl text-xs shadow-xs cursor-pointer transition-colors"
              >
                Confirm Unlock Override
              </button>
            </div>
          </div>
        </div>
      )}

      {/* RESET BASELINE CONFIRMATION MODAL */}
      {resetConfirmOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="reset-baseline-title"
          className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <div
            ref={resetModalRef}
            className="bg-card border border-border rounded-2xl p-5 max-w-md w-full shadow-2xl space-y-3.5 animate-in fade-in zoom-in-95 duration-200"
          >
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 bg-rose-50 dark:bg-rose-950/60 text-rose-600 dark:text-rose-400 border border-rose-200/80 dark:border-rose-900/60 rounded-xl flex items-center justify-center shrink-0">
                <RotateCcw className="w-5 h-5" />
              </div>
              <div>
                <h3 id="reset-baseline-title" className="font-black text-sm text-foreground">Reset to 64 Baseline Rules?</h3>
                <span className="text-xs text-rose-500 font-bold">Synchronize with Official ACSE Specification</span>
              </div>
            </div>

            <p className="text-xs text-muted-foreground leading-relaxed">
              This will reset all 64 institutional rules in PostgreSQL to their factory weights, categories, parameters, and lock states. Custom rules you created will remain untouched.
            </p>

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setResetConfirmOpen(false)}
                className="px-3.5 py-1.5 bg-muted text-foreground font-bold rounded-xl text-xs hover:bg-muted/80 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleResetBaseline}
                disabled={saving}
                className="px-4 py-1.5 bg-rose-600 hover:bg-rose-700 text-white font-bold rounded-xl text-xs shadow-xs cursor-pointer transition-colors disabled:opacity-50"
              >
                {saving ? 'Resetting...' : 'Yes, Reset Baseline'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ADD CUSTOM RULE MODAL */}
      {showAddModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="add-constraint-title"
          className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <form
            ref={addModalRef}
            onSubmit={handleCreateRule}
            className="bg-card border border-border rounded-2xl p-5 max-w-xl w-full max-h-[90vh] overflow-y-auto shadow-2xl space-y-3.5 animate-in fade-in zoom-in-95 duration-200"
          >
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div className="flex items-center gap-2">
                <div className="p-1.5 bg-blue-50 dark:bg-blue-950 text-blue-600 dark:text-blue-400 rounded-lg">
                  <Plus className="w-4 h-4" />
                </div>
                <h3 id="add-constraint-title" className="font-black text-sm text-foreground">Add New Custom Constraint Rule</h3>
              </div>
              <button
                type="button"
                aria-label="Close add custom rule modal"
                onClick={() => setShowAddModal(false)}
                className="text-muted-foreground hover:text-foreground p-1 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3 text-xs">
              <div>
                <label htmlFor="new-rule-template" className="block font-bold text-foreground mb-1">
                  Execution Rule Template
                </label>
                <select
                  id="new-rule-template"
                  value={newRuleKind}
                  onChange={(e) => {
                    const kind = e.target.value;
                    const tpl = CUSTOM_RULE_TEMPLATES[kind];
                    setNewRuleKind(kind);
                    if (tpl) {
                      const nextType = tpl.defaultType;
                      const nextWeight = nextType === 'HARD' ? 10000 : 50;
                      setNewRule((prev) => ({
                        ...prev,
                        type: nextType,
                        weight: nextWeight,
                        default_weight: nextWeight,
                        parameters_json: JSON.stringify(tpl.params, null, 2),
                      }));
                    }
                  }}
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background font-bold text-foreground cursor-pointer"
                >
                  {Object.entries(CUSTOM_RULE_TEMPLATES).map(([kind, tpl]) => (
                    <option key={kind} value={kind}>
                      {tpl.label}
                    </option>
                  ))}
                </select>
                {CUSTOM_RULE_TEMPLATES[newRuleKind] && (
                  <p className="mt-1 text-[10px] text-muted-foreground leading-snug">
                    {CUSTOM_RULE_TEMPLATES[newRuleKind].hint}
                  </p>
                )}
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="new-rule-code" className="block font-bold text-foreground mb-1">Rule Code (e.g. CUSTOM-01)</label>
                  <input
                    id="new-rule-code"
                    type="text"
                    required
                    placeholder="CUSTOM-01"
                    value={newRule.code}
                    onChange={(e) => setNewRule({ ...newRule, code: e.target.value.toUpperCase() })}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background font-mono font-bold text-foreground"
                  />
                </div>

                <div>
                  <label htmlFor="new-rule-type" className="block font-bold text-foreground mb-1">Constraint Strictness</label>
                  <select
                    id="new-rule-type"
                    value={newRule.type}
                    onChange={(e) => {
                      const nextType = e.target.value as 'HARD' | 'SOFT';
                      setNewRule({
                        ...newRule,
                        type: nextType,
                        weight: nextType === 'HARD' ? 10000 : 50,
                        default_weight: nextType === 'HARD' ? 10000 : 50,
                      });
                    }}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background font-bold text-foreground cursor-pointer"
                  >
                    <option value="SOFT">SOFT (Weighted Quality Goal)</option>
                    <option value="HARD">HARD (Zero-Tolerance Invariant)</option>
                  </select>
                </div>
              </div>

              <div>
                <label htmlFor="new-rule-name" className="block font-bold text-foreground mb-1">Rule Name</label>
                <input
                  id="new-rule-name"
                  type="text"
                  required
                  placeholder="e.g. Special Guest Lecture Friday Lock"
                  value={newRule.name}
                  onChange={(e) => setNewRule({ ...newRule, name: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background font-bold text-foreground"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="new-rule-category" className="block font-bold text-foreground mb-1">Category</label>
                  <select
                    id="new-rule-category"
                    value={newRule.category}
                    onChange={(e) => setNewRule({ ...newRule, category: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background font-bold text-foreground cursor-pointer"
                  >
                    <option value="TEMPORAL_LOCK">Daily Grid &amp; Schedule Locks</option>
                    <option value="FACULTY_WORKLOAD">Faculty Workload Limits</option>
                    <option value="SECTION_QUOTA">Student Quotas &amp; Curriculum</option>
                    <option value="ROOM_EXCLUSIVITY">Venues &amp; Room Allocations</option>
                    <option value="BUILDING_TRANSIT">Campus Walking &amp; Transit</option>
                    <option value="CUSTOM">Custom Rule</option>
                  </select>
                </div>

                <div>
                  <label htmlFor="new-rule-weight" className="block font-bold text-foreground mb-1">Weight Penalty</label>
                  <input
                    id="new-rule-weight"
                    type="number"
                    disabled={newRule.type === 'HARD'}
                    value={newRule.weight}
                    onChange={(e) => setNewRule({ ...newRule, weight: parseInt(e.target.value) || 0, default_weight: parseInt(e.target.value) || 0 })}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background font-bold text-foreground disabled:opacity-50"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="new-rule-desc" className="block font-bold text-foreground mb-1">Description / Purpose</label>
                <textarea
                  id="new-rule-desc"
                  rows={2}
                  placeholder="Explain what this rule does and why it is required..."
                  value={newRule.description}
                  onChange={(e) => setNewRule({ ...newRule, description: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background text-foreground font-medium"
                />
              </div>

              <div>
                <label htmlFor="new-rule-params" className="block font-bold text-foreground mb-1">Parameters (JSON format)</label>
                <textarea
                  id="new-rule-params"
                  rows={3}
                  value={newRule.parameters_json}
                  onChange={(e) => setNewRule({ ...newRule, parameters_json: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background font-mono text-[11px] text-foreground"
                />
              </div>
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-border">
              <button
                type="button"
                onClick={() => setShowAddModal(false)}
                className="px-3.5 py-1.5 bg-muted text-foreground font-bold rounded-xl text-xs hover:bg-muted/80 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="px-4 py-1.5 bg-primary hover:bg-primary-hover text-primary-foreground font-bold rounded-xl text-xs shadow-xs cursor-pointer transition-colors active:scale-[0.98]"
              >
                {saving ? 'Creating...' : 'Register Rule in Database'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
