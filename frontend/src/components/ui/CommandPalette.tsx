'use client';

import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import { useRouter } from 'next/navigation';
import {
  Search,
  LayoutDashboard,
  Calendar,
  Settings,
  Upload,
  Download,
  Sparkles,
  User,
  Building,
  BookOpen,
  Activity,
  ArrowRight,
  ShieldCheck,
  Zap,
  Clock,
  Sun,
  BarChart3,
  Bot,
  GraduationCap,
  Users,
  FileText,
  Layers,
  Columns,
  AlertTriangle,
  Repeat,
  Scale,
  Sliders,
  Trash2,
} from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { AUTH_STATE_EVENT } from '@/lib/auth';
import { getActiveVersion, getSavedState, GLOBAL_VERSION_LABEL_KEY } from '@/lib/persistence';
import { toast } from '@/hooks/useToast';
import { useTheme } from '@/hooks/useTheme';
import { useFocusTrap } from '@/hooks/useFocusTrap';

interface CommandPaletteProps {
  isOpen: boolean;
  onClose: () => void;
}

type CategoryType = 'All' | 'Navigation' | 'Sections' | 'Faculty' | 'Venues & Labs' | 'Curriculum' | 'AI Actions';

interface CommandItem {
  id: string;
  category: 'Navigation' | 'Sections' | 'Faculty' | 'Venues & Labs' | 'Curriculum' | 'AI Actions';
  title: string;
  description: string;
  icon: React.ReactNode;
  action: () => void;
}

// Substring highlight component
function HighlightedText({ text, query }: { text: string; query: string }) {
  if (!query.trim()) return <>{text}</>;
  const escapedQuery = query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const parts = text.split(new RegExp(`(${escapedQuery})`, 'gi'));
  return (
    <>
      {parts.map((part, i) =>
        part.toLowerCase() === query.toLowerCase() ? (
          <mark
            key={i}
            className="bg-amber-200/90 dark:bg-amber-900/70 text-slate-900 dark:text-slate-100 rounded-xs px-0.5"
          >
            {part}
          </mark>
        ) : (
          part
        )
      )}
    </>
  );
}

export function CommandPalette({ isOpen, onClose }: CommandPaletteProps) {
  const [query, setQuery] = useState('');
  const [activeCategory, setActiveCategory] = useState<CategoryType>('All');
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [recentSearches, setRecentSearches] = useState<string[]>([]);
  const router = useRouter();
  const { toggleTheme } = useTheme();
  const listRef = useRef<HTMLDivElement>(null);

  // Dynamic Live DB entities
  const [sections, setSections] = useState<any[]>([]);
  const [faculty, setFaculty] = useState<any[]>([]);
  const [rooms, setRooms] = useState<any[]>([]);
  const [subjects, setSubjects] = useState<any[]>([]);
  const [loadingEntities, setLoadingEntities] = useState(false);
  const [activeVersionId, setActiveVersionId] = useState<string>('');
  const [activeVersionLabel, setActiveVersionLabel] = useState<string>('');

  // Keep target timetable version synchronized with URL, localStorage, and TopBar changes
  const syncActiveVersion = useCallback(() => {
    if (typeof window === 'undefined') return;
    const urlVid = new URLSearchParams(window.location.search).get('version_id');
    const vid = (urlVid && urlVid.trim()) || getActiveVersion('') || '';
    setActiveVersionId(vid);
    const label = getSavedState(GLOBAL_VERSION_LABEL_KEY, undefined, '');
    setActiveVersionLabel(label || (vid ? `V#${vid}` : ''));
  }, []);

  useEffect(() => {
    if (isOpen) syncActiveVersion();
  }, [isOpen, syncActiveVersion]);

  useEffect(() => {
    const onVersionChange = (ev: Event) => {
      const detail = (ev as CustomEvent<{ id?: string; label?: string } | null>).detail;
      if (detail?.id) {
        setActiveVersionId(String(detail.id));
        setActiveVersionLabel(detail.label || `V#${detail.id}`);
      } else {
        syncActiveVersion();
      }
    };
    window.addEventListener('vfstr-version-change', onVersionChange);
    return () => window.removeEventListener('vfstr-version-change', onVersionChange);
  }, [syncActiveVersion]);

  const buildScheduleUrl = useCallback(
    (params: Record<string, string>) => {
      const sp = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v) sp.set(k, v);
      });
      if (activeVersionId && !sp.has('version_id')) {
        sp.set('version_id', activeVersionId);
      }
      const qs = sp.toString();
      return qs ? `/schedule?${qs}` : '/schedule';
    },
    [activeVersionId]
  );

  // Clear tenant-scoped live entities immediately on sign-out or tenant switch
  useEffect(() => {
    const clearTenantEntities = () => {
      setSections([]);
      setFaculty([]);
      setRooms([]);
      setSubjects([]);
    };
    window.addEventListener(AUTH_STATE_EVENT, clearTenantEntities);
    return () => window.removeEventListener(AUTH_STATE_EVENT, clearTenantEntities);
  }, []);

  // Load recent searches from localStorage
  useEffect(() => {
    try {
      const stored = localStorage.getItem('vfstr_recent_searches');
      if (stored) {
        const parsed = JSON.parse(stored);
        if (Array.isArray(parsed)) setRecentSearches(parsed.filter((s): s is string => typeof s === 'string').slice(0, 6));
      }
    } catch {}
  }, []);

  const saveRecentSearch = useCallback((term: string) => {
    const cleaned = term.trim();
    if (!cleaned) return;
    setRecentSearches((prev) => {
      const updated = [cleaned, ...prev.filter((s) => s.toLowerCase() !== cleaned.toLowerCase())].slice(0, 6);
      try {
        localStorage.setItem('vfstr_recent_searches', JSON.stringify(updated));
      } catch {}
      return updated;
    });
  }, []);

  const clearRecentSearches = useCallback(() => {
    setRecentSearches([]);
    try {
      localStorage.removeItem('vfstr_recent_searches');
    } catch {}
  }, []);

  // Fetch live DB entities on open
  useEffect(() => {
    if (!isOpen) return;
    let active = true;
    setLoadingEntities(true);
    Promise.all([
      timetableApi.getSections().catch(() => ({ data: [] })),
      timetableApi.getFaculty().catch(() => ({ data: [] })),
      timetableApi.getRooms().catch(() => ({ data: [] })),
      timetableApi.getSubjects().catch(() => ({ data: [] })),
    ])
      .then(([secRes, facRes, roomRes, subRes]) => {
        if (!active) return;
        setSections(Array.isArray(secRes.data) ? secRes.data : (secRes.data as any)?.items || []);
        setFaculty(Array.isArray(facRes.data) ? facRes.data : (facRes.data as any)?.items || []);
        setRooms(Array.isArray(roomRes.data) ? roomRes.data : (roomRes.data as any)?.items || []);
        setSubjects(Array.isArray(subRes.data) ? subRes.data : (subRes.data as any)?.items || []);
      })
      .finally(() => {
        if (active) setLoadingEntities(false);
      });
    return () => {
      active = false;
    };
  }, [isOpen]);

  const navigateTo = useCallback(
    (path: string, label: string) => {
      saveRecentSearch(label);
      router.push(path);
      toast.info(`Navigated to ${label}`);
      onClose();
    },
    [router, onClose, saveRecentSearch]
  );

  // Static Navigation & Quick Actions covering every route & studio tab
  const staticItems: CommandItem[] = useMemo(
    () => [
      {
        id: 'nav-dashboard',
        category: 'Navigation',
        title: 'Dashboard Overview',
        description: 'View university timetable operations, live metrics, and dataset benchmarks',
        icon: <LayoutDashboard className="w-4 h-4 text-blue-600 dark:text-blue-400" />,
        action: () => navigateTo('/', 'Dashboard'),
      },
      {
        id: 'nav-onboarding',
        category: 'Navigation',
        title: 'College Onboarding & Setup',
        description: 'Create institutions, structure, calendars, resources, policies, and readiness review',
        icon: <GraduationCap className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />,
        action: () => navigateTo('/onboarding', 'College Onboarding'),
      },
      {
        id: 'nav-schedule',
        category: 'Navigation',
        title: 'Timetable Grid Workbench',
        description: 'Interactive section grids, drag-and-drop editing, and clash inspection',
        icon: <Calendar className="w-4 h-4 text-blue-600 dark:text-blue-400" />,
        action: () => navigateTo(buildScheduleUrl({ mode: 'matrix' }), 'Schedule Workbench'),
      },
      {
        id: 'nav-schedule-compare',
        category: 'Navigation',
        title: 'Compare Sections',
        description: 'Side-by-side section timetable comparison and overlap audit',
        icon: <Columns className="w-4 h-4 text-purple-600 dark:text-purple-400" />,
        action: () => navigateTo(buildScheduleUrl({ mode: 'compare' }), 'Compare Sections'),
      },
      {
        id: 'nav-schedule-stack',
        category: 'Navigation',
        title: 'Cohort Stack Explorer',
        description: 'Stack and sort all sections by year, branch, shift, slots, and clashes',
        icon: <Layers className="w-4 h-4 text-amber-600 dark:text-amber-400" />,
        action: () => navigateTo(buildScheduleUrl({ mode: 'stack' }), 'Cohort Stack'),
      },
      {
        id: 'nav-schedule-venues',
        category: 'Navigation',
        title: 'Free Venue Inspector',
        description: 'Check vacant rooms, labs, and weekly room utilization matrices',
        icon: <Building className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />,
        action: () => navigateTo(buildScheduleUrl({ mode: 'inspector' }), 'Venue Inspector'),
      },
      {
        id: 'nav-agent',
        category: 'AI Actions',
        title: 'Autonomous Agent Studio',
        description: 'Multi-agent timetable builder, disruption repair, substitutes, exams, and quality',
        icon: <Bot className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />,
        action: () => navigateTo('/agent', 'Agent Studio'),
      },
      {
        id: 'nav-agent-disruptions',
        category: 'AI Actions',
        title: 'Disruptions & Incident Repair',
        description: 'Handle room outages, faculty absences, and pedagogical policy audits',
        icon: <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400" />,
        action: () => navigateTo('/agent?tab=disruptions', 'Disruptions'),
      },
      {
        id: 'nav-agent-substitute',
        category: 'AI Actions',
        title: 'Faculty Substitutions',
        description: 'Find eligible cover faculty and track WhatsApp replacement offers',
        icon: <Repeat className="w-4 h-4 text-teal-600 dark:text-teal-400" />,
        action: () => navigateTo('/agent?tab=substitute', 'Faculty Substitutions'),
      },
      {
        id: 'nav-agent-exam',
        category: 'AI Actions',
        title: 'Examination Planning',
        description: 'Configure branch/section exam timings, seating plans, and invigilation duties',
        icon: <FileText className="w-4 h-4 text-blue-600 dark:text-blue-400" />,
        action: () => navigateTo('/agent?tab=exam', 'Examination Planning'),
      },
      {
        id: 'nav-agent-quality',
        category: 'AI Actions',
        title: 'Quality & Pareto Explorer',
        description: 'Inspect quality tradeoffs across generated timetable candidates',
        icon: <Scale className="w-4 h-4 text-purple-600 dark:text-purple-400" />,
        action: () => navigateTo('/agent?tab=quality', 'Quality Explorer'),
      },
      {
        id: 'nav-ai-scheduler',
        category: 'AI Actions',
        title: 'AI Draft Generator',
        description: 'Run OR-Tools CP-SAT solver wizard to generate validated timetable candidates',
        icon: <Sparkles className="w-4 h-4 text-purple-600 dark:text-purple-400" />,
        action: () => navigateTo('/ai-scheduler', 'AI Draft Generator'),
      },
      {
        id: 'nav-academic-policies',
        category: 'Navigation',
        title: 'Academic Policy Approvals',
        description: 'Manage regulation drafts, approval requests, and policy history',
        icon: <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />,
        action: () => navigateTo('/academic-policies', 'Academic Policy Approvals'),
      },
      {
        id: 'nav-self-service',
        category: 'Navigation',
        title: 'Self-Service & Approvals',
        description: 'Faculty availability preferences, room manager requests, and review queue',
        icon: <Users className="w-4 h-4 text-sky-600 dark:text-sky-400" />,
        action: () => navigateTo('/self-service', 'Self-Service & Approvals'),
      },
      {
        id: 'nav-constraints',
        category: 'Navigation',
        title: 'Rules & Constraints Engine',
        description: 'Configure hard and soft scheduling rules, weights, and custom definitions',
        icon: <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />,
        action: () => navigateTo('/constraints', 'Rules & Constraints Engine'),
      },
      {
        id: 'nav-configure',
        category: 'Navigation',
        title: 'Data Management Hub',
        description: 'Manage departments, faculty, rooms, courses, sections, and teaching assignments',
        icon: <Settings className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />,
        action: () => navigateTo('/configure', 'Data Management'),
      },
      {
        id: 'nav-analytics',
        category: 'Navigation',
        title: 'Analytics Observatory',
        description: 'Explore space utilization, workload balance, and solver quality metrics',
        icon: <BarChart3 className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />,
        action: () => navigateTo('/analytics', 'Analytics Observatory'),
      },
      {
        id: 'nav-analytics-reports',
        category: 'Navigation',
        title: 'Scheduled Analytics Reports',
        description: 'Configure recurring weekly or monthly email reports for stakeholders',
        icon: <FileText className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />,
        action: () => navigateTo('/analytics/reports', 'Scheduled Reports'),
      },
      {
        id: 'nav-analytics-scenarios',
        category: 'Navigation',
        title: 'What-If Scenarios',
        description: 'Compare hypothetical scheduling changes and capacity impacts',
        icon: <BarChart3 className="w-4 h-4 text-purple-600 dark:text-purple-400" />,
        action: () => navigateTo('/analytics/scenarios', 'What-If Scenarios'),
      },
      {
        id: 'nav-telemetry',
        category: 'Navigation',
        title: 'Live Telemetry & Health',
        description: 'Inspect backend status, database metrics, worker probes, and system logs',
        icon: <Activity className="w-4 h-4 text-teal-600 dark:text-teal-400" />,
        action: () => navigateTo('/telemetry', 'Live Telemetry'),
      },
      {
        id: 'nav-import',
        category: 'Navigation',
        title: 'Excel Import Wizard',
        description: 'Upload and reconcile institutional Excel/CSV workbooks before saving',
        icon: <Upload className="w-4 h-4 text-amber-600 dark:text-amber-400" />,
        action: () => navigateTo('/import', 'Import Wizard'),
      },
      {
        id: 'nav-export',
        category: 'Navigation',
        title: 'Multi-Format Export Hub',
        description: 'Download section PDFs, faculty iCal (.ics) feeds, and Excel workbooks',
        icon: <Download className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />,
        action: () => navigateTo('/export', 'Export Hub'),
      },
      {
        id: 'nav-settings',
        category: 'Navigation',
        title: 'System Settings',
        description: 'Configure institution preferences, WhatsApp gateway, and operational settings',
        icon: <Sliders className="w-4 h-4 text-slate-600 dark:text-slate-400" />,
        action: () => navigateTo('/settings', 'System Settings'),
      },
      {
        id: 'action-solver',
        category: 'AI Actions',
        title: 'Execute CP-SAT AI Solver Engine',
        description: 'Run OR-Tools CP-SAT engine to generate a validated timetable candidate',
        icon: <Zap className="w-4 h-4 text-amber-500" />,
        action: () => navigateTo('/schedule?action=solve', 'AI Solver'),
      },
      {
        id: 'action-theme',
        category: 'AI Actions',
        title: 'Toggle Color Theme',
        description: 'Switch application between Light Mode and Dark Mode',
        icon: <Sun className="w-4 h-4 text-amber-500" />,
        action: () => {
          toggleTheme();
          toast.success('Color theme updated');
          onClose();
        },
      },
    ],
    [navigateTo, buildScheduleUrl, toggleTheme, onClose]
  );

  // Dynamic Section items (All sections searchable, opens section timetable in selected version)
  const sectionItems: CommandItem[] = useMemo(() => {
    const verSuffix = activeVersionLabel ? ` • ${activeVersionLabel}` : '';
    return sections.map((s: any, idx: number) => {
      const sName = typeof s === 'string' ? s : s.name || s.section_name || `Section ${idx + 1}`;
      return {
        id: `sec-${idx}`,
        category: 'Sections',
        title: `Section ${sName} Timetable`,
        description: `Jump directly to ${sName} weekly timetable matrix${verSuffix}`,
        icon: <BookOpen className="w-4 h-4 text-cyan-600 dark:text-cyan-400" />,
        action: () =>
          navigateTo(buildScheduleUrl({ mode: 'matrix', section: sName }), `Section ${sName}`),
      };
    });
  }, [sections, navigateTo, buildScheduleUrl, activeVersionLabel]);

  // Dynamic Faculty items (All faculty searchable, jumps to Faculty Schedule View in selected version)
  const facultyItems: CommandItem[] = useMemo(() => {
    const verSuffix = activeVersionLabel ? ` • ${activeVersionLabel}` : '';
    return faculty.map((f: any) => ({
      id: `fac-${f.id}`,
      category: 'Faculty',
      title: `Faculty: ${f.name}`,
      description: `${f.designation || 'Instructor'} • ${f.employee_id || `ID-${f.id}`} • Weekly timetable${verSuffix}`,
      icon: <User className="w-4 h-4 text-violet-600 dark:text-violet-400" />,
      action: () =>
        navigateTo(
          buildScheduleUrl({ mode: 'faculty', faculty_id: String(f.id) }),
          `Faculty ${f.name} Schedule`
        ),
    }));
  }, [faculty, navigateTo, buildScheduleUrl, activeVersionLabel]);

  // Dynamic Room items (All rooms searchable, jumps directly to Weekly Room Matrix in selected version)
  const roomItems: CommandItem[] = useMemo(() => {
    const verSuffix = activeVersionLabel ? ` • ${activeVersionLabel}` : '';
    return rooms.map((r: any) => ({
      id: `room-${r.id}`,
      category: 'Venues & Labs',
      title: `Venue: Room ${r.code}`,
      description: `${r.type || r.room_type || 'Classroom'} • ${r.capacity || 60} Seats • Weekly room timetable${verSuffix}`,
      icon: <Building className="w-4 h-4 text-rose-600 dark:text-rose-400" />,
      action: () =>
        navigateTo(
          buildScheduleUrl({ mode: 'inspector', room_code: String(r.code) }),
          `Venue ${r.code} Timetable`
        ),
    }));
  }, [rooms, navigateTo, buildScheduleUrl, activeVersionLabel]);

  // Dynamic Subject items (All subjects searchable, jumps to Cohort Stack filtered by course code in selected version)
  const subjectItems: CommandItem[] = useMemo(() => {
    const verSuffix = activeVersionLabel ? ` • ${activeVersionLabel}` : '';
    return subjects.map((sub: any) => ({
      id: `sub-${sub.id}`,
      category: 'Curriculum',
      title: `Course: ${sub.code}`,
      description: `${sub.full_name || 'Subject Course'} • L:${sub.lecture_hours || 3} T:${sub.tutorial_hours || 0} P:${sub.lab_hours || 0} • Find in timetable${verSuffix}`,
      icon: <BookOpen className="w-4 h-4 text-amber-600 dark:text-amber-400" />,
      action: () =>
        navigateTo(
          buildScheduleUrl({ mode: 'stack', search: String(sub.code) }),
          `Course ${sub.code} Timetable`
        ),
    }));
  }, [subjects, navigateTo, buildScheduleUrl, activeVersionLabel]);

  // Combine all searchable command items
  const allItems = useMemo(() => {
    return [...staticItems, ...sectionItems, ...facultyItems, ...roomItems, ...subjectItems];
  }, [staticItems, sectionItems, facultyItems, roomItems, subjectItems]);

  const categoryCounts = useMemo(() => {
    const counts: Record<CategoryType, number> = {
      All: allItems.length,
      Navigation: 0,
      Sections: 0,
      Faculty: 0,
      'Venues & Labs': 0,
      Curriculum: 0,
      'AI Actions': 0,
    };
    for (const item of allItems) counts[item.category] += 1;
    return counts;
  }, [allItems]);

  // Filter items by category and query (multi-word matching)
  const filteredItems = useMemo(() => {
    let items = allItems;
    if (activeCategory !== 'All') {
      items = items.filter((item) => item.category === activeCategory);
    }

    if (!query.trim()) return items.slice(0, 20);
    const terms = query.toLowerCase().trim().split(/\s+/);
    return items
      .filter((item) => {
        const hay = `${item.title} ${item.description} ${item.category}`.toLowerCase();
        return terms.every((term) => hay.includes(term));
      })
      .slice(0, 50);
  }, [allItems, activeCategory, query]);

  // Keep selected item scrolled into view during arrow-key navigation
  useEffect(() => {
    if (!isOpen || !listRef.current) return;
    const activeEl = listRef.current.querySelector(`[data-cmd-index="${selectedIndex}"]`);
    if (activeEl instanceof HTMLElement) {
      activeEl.scrollIntoView({ block: 'nearest' });
    }
  }, [selectedIndex, isOpen]);

  // Keyboard Navigation Listener
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (isOpen) onClose();
      }
      if (e.key === 'Escape' && isOpen) {
        onClose();
      }
      if (isOpen && filteredItems.length > 0) {
        if (e.key === 'ArrowDown') {
          e.preventDefault();
          setSelectedIndex((prev) => (prev + 1) % filteredItems.length);
        } else if (e.key === 'ArrowUp') {
          e.preventDefault();
          setSelectedIndex((prev) => (prev - 1 + filteredItems.length) % filteredItems.length);
        } else if (e.key === 'Enter') {
          e.preventDefault();
          if (filteredItems[selectedIndex]) {
            filteredItems[selectedIndex].action();
          }
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose, filteredItems, selectedIndex]);

  // Reset selected index on query or category change
  useEffect(() => {
    setSelectedIndex(0);
  }, [query, activeCategory]);

  const dialogRef = useFocusTrap<HTMLDivElement>(isOpen, onClose);

  if (!isOpen) return null;

  const categories: CategoryType[] = [
    'All',
    'Navigation',
    'Sections',
    'Faculty',
    'Venues & Labs',
    'Curriculum',
    'AI Actions',
  ];

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-start justify-center pt-16 px-4 bg-slate-950/70 backdrop-blur-md transition-opacity"
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label="Command Palette"
        onClick={(e) => e.stopPropagation()}
        tabIndex={-1}
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl shadow-2xl max-w-3xl w-full overflow-hidden flex flex-col max-h-[85vh] animate-in fade-in zoom-in-95 duration-150 focus:outline-none"
      >
        {/* Input Header */}
        <div className="flex items-center px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 gap-3">
          <Search className="w-5 h-5 text-blue-600 dark:text-blue-400 shrink-0" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Type command or search sections, faculty, or rooms..."
            className="w-full bg-transparent text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-500 dark:placeholder:text-slate-400 focus:outline-none font-medium"
            autoFocus
          />
          {query && (
            <button
              onClick={() => setQuery('')}
              className="p-1 text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-white font-bold text-xs"
            >
              ✕
            </button>
          )}
          <button
            onClick={onClose}
            className="p-1 text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-white rounded-md text-xs font-bold"
          >
            Esc
          </button>
        </div>

        {/* Category Tabs */}
        <div className="flex flex-wrap items-center gap-1.5 px-4 py-2 border-b border-slate-100 dark:border-slate-800/80 text-[11px] bg-slate-50/70 dark:bg-slate-950/50">
          {categories.map((cat) => {
            const isActive = activeCategory === cat;
            return (
              <button
                key={cat}
                type="button"
                aria-pressed={isActive}
                onClick={() => setActiveCategory(cat)}
                className={`px-2.5 py-1 rounded-lg font-bold shrink-0 transition-colors cursor-pointer inline-flex items-center gap-1.5 ${
                  isActive
                    ? 'bg-primary text-primary-foreground shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200/60 dark:hover:bg-slate-800'
                }`}
              >
                <span>{cat}</span>
                <span className={`text-[10px] font-mono tabular-nums ${isActive ? 'text-primary-foreground/90' : 'text-slate-600 dark:text-slate-400'}`}>
                  {categoryCounts[cat]}
                </span>
              </button>
            );
          })}
        </div>

        {/* Recent Searches (when query is empty) */}
        {!query && recentSearches.length > 0 && (
          <div className="px-4 py-2 bg-slate-50/50 dark:bg-slate-950/30 border-b border-slate-100 dark:border-slate-800 flex items-center gap-2 overflow-x-auto text-[11px]">
            <Clock className="w-3.5 h-3.5 text-slate-500 dark:text-slate-400 shrink-0" />
            <span className="text-slate-500 dark:text-slate-400 font-semibold shrink-0">Recent:</span>
            {recentSearches.map((term, i) => (
              <button
                key={i}
                type="button"
                onClick={() => setQuery(term)}
                className="px-2 py-0.5 rounded-md bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:border-blue-400 shrink-0 cursor-pointer"
              >
                {term}
              </button>
            ))}
            <button
              type="button"
              onClick={clearRecentSearches}
              aria-label="Clear recent searches"
              className="ml-auto px-1.5 py-0.5 rounded text-[10.5px] font-semibold text-slate-500 hover:text-rose-600 inline-flex items-center gap-1 shrink-0 cursor-pointer"
            >
              <Trash2 className="w-3 h-3" />
              Clear
            </button>
          </div>
        )}

        {/* Results Body */}
        <div ref={listRef} className="flex-1 overflow-y-auto p-3 space-y-1">
          {loadingEntities && query.trim().length > 0 && (
            <div className="px-3 py-1 text-[11px] text-slate-500 dark:text-slate-400">
              Loading live sections, faculty, rooms, and courses…
            </div>
          )}
          {filteredItems.length === 0 ? (
            <div className="py-12 text-center text-xs text-slate-500 dark:text-slate-400 space-y-1">
              <p className="font-semibold text-slate-700 dark:text-slate-300">
                No matching results found for &quot;{query}&quot;
              </p>
              <p className="text-[11px]">Try switching category or searching with a different term.</p>
            </div>
          ) : (
            filteredItems.map((item, idx) => {
              const isSelected = idx === selectedIndex;
              return (
                <button
                  key={item.id}
                  data-cmd-index={idx}
                  onClick={item.action}
                  onMouseEnter={() => setSelectedIndex(idx)}
                  className={`w-full flex items-center justify-between p-3 rounded-2xl text-left transition-all cursor-pointer border ${
                    isSelected
                      ? 'bg-blue-50 dark:bg-blue-950/70 border-blue-300 dark:border-blue-700 shadow-xs'
                      : 'bg-white dark:bg-slate-900 border-transparent hover:bg-slate-50 dark:hover:bg-slate-800/60'
                  }`}
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <div
                      className={`p-2 rounded-xl border ${
                        isSelected
                          ? 'bg-white dark:bg-slate-900 border-blue-200 dark:border-blue-700'
                          : 'bg-slate-50 dark:bg-slate-800 border-slate-200 dark:border-slate-700'
                      }`}
                    >
                      {item.icon}
                    </div>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <p className="text-xs font-extrabold text-slate-900 dark:text-slate-100 truncate">
                          <HighlightedText text={item.title} query={query} />
                        </p>
                      </div>
                      <p className="text-[11px] text-slate-600 dark:text-slate-300 truncate mt-0.5 font-medium">
                        <HighlightedText text={item.description} query={query} />
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0 ml-3">
                    <span className="text-[10px] uppercase font-black tracking-wider text-slate-600 dark:text-slate-400 bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded-md border border-slate-200 dark:border-slate-700">
                      {item.category}
                    </span>
                    {isSelected && <ArrowRight className="w-4 h-4 text-blue-600 dark:text-blue-400" />}
                  </div>
                </button>
              );
            })
          )}
        </div>

        {/* Footer info bar */}
        <div className="px-5 py-2.5 bg-slate-50 dark:bg-slate-950 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between text-xs text-slate-600 dark:text-slate-400">
          <div className="flex items-center gap-3 text-[11px]">
            <span>
              Press{' '}
              <kbd className="px-1.5 py-0.5 font-mono text-[10px] bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded font-bold">
                ↑
              </kbd>{' '}
              <kbd className="px-1.5 py-0.5 font-mono text-[10px] bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded font-bold">
                ↓
              </kbd>{' '}
              to navigate
            </span>
            <span>
              <kbd className="px-1.5 py-0.5 font-mono text-[10px] bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 rounded font-bold">
                Enter
              </kbd>{' '}
              to select
            </span>
          </div>
          <span className="font-semibold text-blue-700 dark:text-blue-300 text-[11px] shrink-0">
            {activeVersionLabel ? `Target: ${activeVersionLabel}` : 'Timetable Engine'}
          </span>
        </div>
      </div>
    </div>
  );
}
