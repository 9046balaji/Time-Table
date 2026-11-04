'use client';

import React, { useState, useEffect, useMemo, useCallback } from 'react';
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
  X,
  Bot,
  Activity,
  Layers,
  ArrowRight,
  ShieldCheck,
  Zap,
  Clock,
  Sun,
  Moon,
  CheckCircle,
  BarChart3,
} from 'lucide-react';
import { timetableApi } from '@/lib/api';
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

  // Dynamic Live DB entities
  const [sections, setSections] = useState<any[]>([]);
  const [faculty, setFaculty] = useState<any[]>([]);
  const [rooms, setRooms] = useState<any[]>([]);
  const [subjects, setSubjects] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);

  // Load recent searches from localStorage
  useEffect(() => {
    try {
      const stored = localStorage.getItem('vfstr_recent_searches');
      if (stored) {
        setRecentSearches(JSON.parse(stored).slice(0, 5));
      }
    } catch (e) {}
  }, []);

  const saveRecentSearch = (term: string) => {
    try {
      const updated = [term, ...recentSearches.filter((s) => s.toLowerCase() !== term.toLowerCase())].slice(0, 5);
      setRecentSearches(updated);
      localStorage.setItem('vfstr_recent_searches', JSON.stringify(updated));
    } catch (e) {}
  };

  // Fetch live PostgreSQL entities on open
  useEffect(() => {
    if (isOpen) {
      setLoading(true);
      Promise.all([
        timetableApi.getSections().catch(() => ({ data: [] })),
        timetableApi.getFaculty().catch(() => ({ data: [] })),
        timetableApi.getRooms().catch(() => ({ data: [] })),
        timetableApi.getSubjects().catch(() => ({ data: [] })),
      ])
        .then(([secRes, facRes, roomRes, subRes]) => {
          setSections(Array.isArray(secRes.data) ? secRes.data : (secRes.data as any)?.items || []);
          setFaculty(Array.isArray(facRes.data) ? facRes.data : (facRes.data as any)?.items || []);
          setRooms(Array.isArray(roomRes.data) ? roomRes.data : (roomRes.data as any)?.items || []);
          setSubjects(Array.isArray(subRes.data) ? subRes.data : (subRes.data as any)?.items || []);
        })
        .finally(() => setLoading(false));
    }
  }, [isOpen]);

  const navigateTo = useCallback(
    (path: string, label: string) => {
      saveRecentSearch(label);
      router.push(path);
      toast.info(`Navigated to ${label}`);
      onClose();
    },
    [router, onClose, recentSearches]
  );

  // Static Navigation & AI Actions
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
        id: 'nav-analytics',
        category: 'Navigation',
        title: 'Institutional Analytics Observatory',
        description: 'Explore multi-domain charts: space utilization, AICTE caps, welfare, and solver convergence',
        icon: <BarChart3 className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />,
        action: () => navigateTo('/analytics', 'Analytics Observatory'),
      },
      {
        id: 'nav-ai-scheduler',
        category: 'AI Actions',
        title: 'Autonomous AI Timetable Generator',
        description: 'Run OR-Tools CP-SAT math solver to auto-generate 0-clash master schedules',
        icon: <Sparkles className="w-4 h-4 text-purple-600 dark:text-purple-400" />,
        action: () => navigateTo('/ai-scheduler', 'AI Auto-Scheduler'),
      },
      {
        id: 'nav-schedule',
        category: 'Navigation',
        title: 'Timetable Grid Workbench',
        description: 'Interactive section grids, side-by-side comparison, and faculty view',
        icon: <Calendar className="w-4 h-4 text-blue-600 dark:text-blue-400" />,
        action: () => navigateTo('/schedule', 'Schedule Workbench'),
      },
      {
        id: 'nav-telemetry',
        category: 'Navigation',
        title: 'Live IoT Telemetry & Room Matrix',
        description: 'Stream edge headcounts, Kalman filter data, and system metrics',
        icon: <Activity className="w-4 h-4 text-teal-600 dark:text-teal-400" />,
        action: () => navigateTo('/telemetry', 'Live Telemetry'),
      },
      {
        id: 'nav-constraints',
        category: 'Navigation',
        title: 'Rules & Constraints Engine',
        description: 'Manage 64 baseline hard/soft rules, locking, weights, and custom constraint definitions',
        icon: <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />,
        action: () => navigateTo('/constraints', 'Rules & Constraints Engine'),
      },
      {
        id: 'nav-configure',
        category: 'Navigation',
        title: 'Master Data Profiler Hub',
        description: 'Manage Faculty Dossiers, Venue Specifications, and Curriculum Subjects',
        icon: <Settings className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />,
        action: () => navigateTo('/configure', 'Data Management'),
      },
      {
        id: 'nav-import',
        category: 'Navigation',
        title: 'Excel Import Wizard',
        description: 'Upload new Excel revisions or audit V5 baseline dataset (51 clashes)',
        icon: <Upload className="w-4 h-4 text-amber-600 dark:text-amber-400" />,
        action: () => navigateTo('/import', 'Import Wizard'),
      },
      {
        id: 'nav-export',
        category: 'Navigation',
        title: 'Multi-Format Export Hub',
        description: 'Generate section PDFs, faculty iCal (.ics) feeds, and Excel workbooks',
        icon: <Download className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />,
        action: () => navigateTo('/export', 'Export Hub'),
      },
      {
        id: 'action-solver',
        category: 'AI Actions',
        title: 'Execute CP-SAT AI Solver Engine',
        description: 'Run OR-Tools parallel portfolio engine to generate 100% clash-free timetable',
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
    [navigateTo, toggleTheme, onClose]
  );

  // Dynamic Section items (All sections searchable)
  const sectionItems: CommandItem[] = useMemo(() => {
    return sections.map((s: any, idx: number) => {
      const sName = typeof s === 'string' ? s : s.name || s.section_name || `Section ${idx + 1}`;
      return {
        id: `sec-${idx}`,
        category: 'Sections',
        title: `Section ${sName} Schedule`,
        description: `Jump directly to ${sName} weekly timetable matrix`,
        icon: <BookOpen className="w-4 h-4 text-cyan-600 dark:text-cyan-400" />,
        action: () => navigateTo(`/schedule?section=${encodeURIComponent(sName)}`, `Section ${sName}`),
      };
    });
  }, [sections, navigateTo]);

  // Dynamic Faculty items (All faculty searchable, jumps to Faculty Schedule View)
  const facultyItems: CommandItem[] = useMemo(() => {
    return faculty.map((f: any) => ({
      id: `fac-${f.id}`,
      category: 'Faculty',
      title: `Faculty: ${f.name}`,
      description: `${f.designation || 'Instructor'} • ${f.employee_id || `VF-${f.id}`} • ${f.phone || 'ACSE Dept'}`,
      icon: <User className="w-4 h-4 text-violet-600 dark:text-violet-400" />,
      action: () =>
        navigateTo(`/schedule?mode=faculty&faculty_id=${f.id}`, `Faculty ${f.name} Schedule`),
    }));
  }, [faculty, navigateTo]);

  // Dynamic Room items (All rooms searchable)
  const roomItems: CommandItem[] = useMemo(() => {
    return rooms.map((r: any) => ({
      id: `room-${r.id}`,
      category: 'Venues & Labs',
      title: `Venue: Room ${r.code}`,
      description: `${r.type || r.room_type || 'Classroom'} • Capacity ${r.capacity || 60} Seats • Floor ${r.floor || 6}`,
      icon: <Building className="w-4 h-4 text-rose-600 dark:text-rose-400" />,
      action: () =>
        navigateTo(`/configure?tab=rooms&search=${encodeURIComponent(r.code)}`, `Venue ${r.code}`),
    }));
  }, [rooms, navigateTo]);

  // Dynamic Subject items (All subjects searchable)
  const subjectItems: CommandItem[] = useMemo(() => {
    return subjects.map((sub: any) => ({
      id: `sub-${sub.id}`,
      category: 'Curriculum',
      title: `Course: ${sub.code}`,
      description: `${sub.full_name || 'Subject Course'} • L:${sub.lecture_hours || 3} T:${sub.tutorial_hours || 0} P:${sub.lab_hours || 0}`,
      icon: <BookOpen className="w-4 h-4 text-amber-600 dark:text-amber-400" />,
      action: () =>
        navigateTo(`/configure?tab=subjects&search=${encodeURIComponent(sub.code)}`, `Subject ${sub.code}`),
    }));
  }, [subjects, navigateTo]);

  // Combine all searchable command items
  const allItems = useMemo(() => {
    return [...staticItems, ...sectionItems, ...facultyItems, ...roomItems, ...subjectItems];
  }, [staticItems, sectionItems, facultyItems, roomItems, subjectItems]);

  // Filter items by category and query
  const filteredItems = useMemo(() => {
    let items = allItems;
    if (activeCategory !== 'All') {
      items = items.filter((item) => item.category === activeCategory);
    }

    if (!query.trim()) return items.slice(0, 15);
    const q = query.toLowerCase();
    return items.filter(
      (item) =>
        item.title.toLowerCase().includes(q) ||
        item.description.toLowerCase().includes(q) ||
        item.category.toLowerCase().includes(q)
    ).slice(0, 50);
  }, [allItems, activeCategory, query]);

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
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl shadow-2xl max-w-2xl w-full overflow-hidden flex flex-col max-h-[85vh] animate-in fade-in zoom-in-95 duration-150 focus:outline-none"
      >
        {/* Input Header */}
        <div className="flex items-center px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 gap-3">
          <Search className="w-5 h-5 text-blue-600 dark:text-blue-400 shrink-0" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Type command or search sections (II AIML-A), faculty (Dr. Rao), room (604)..."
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
        <div className="flex items-center gap-1.5 px-4 py-2 border-b border-slate-100 dark:border-slate-800/80 overflow-x-auto text-[11px] bg-slate-50/70 dark:bg-slate-950/50">
          {categories.map((cat) => {
            const isActive = activeCategory === cat;
            return (
              <button
                key={cat}
                onClick={() => setActiveCategory(cat)}
                className={`px-2.5 py-1 rounded-lg font-bold shrink-0 transition-colors cursor-pointer ${
                  isActive
                    ? 'bg-blue-600 text-white shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200/60 dark:hover:bg-slate-800'
                }`}
              >
                {cat}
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
                onClick={() => setQuery(term)}
                className="px-2 py-0.5 rounded-md bg-white dark:bg-slate-850 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:border-blue-400 shrink-0 cursor-pointer"
              >
                {term}
              </button>
            ))}
          </div>
        )}

        {/* Results Body */}
        <div className="flex-1 overflow-y-auto p-3 space-y-1">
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
                        <h5 className="text-xs font-extrabold text-slate-900 dark:text-slate-100 truncate">
                          <HighlightedText text={item.title} query={query} />
                        </h5>
                      </div>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate mt-0.5 font-medium">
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
        <div className="px-5 py-2.5 bg-slate-50 dark:bg-slate-950 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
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
          <span className="font-bold text-blue-600 dark:text-blue-400 text-[11px]">
            VFSTR ACSE Engine
          </span>
        </div>
      </div>
    </div>
  );
}
