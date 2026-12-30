'use client';

import React, { useState, useEffect, Suspense } from 'react';
import { useRouter } from 'next/navigation';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';
import { ToastContainer } from '@/components/ui/ToastContainer';
import { CommandPalette } from '@/components/ui/CommandPalette';
import { HelpModal } from '@/components/ui/HelpModal';
import { RouteProgressBar } from '@/components/ui/RouteProgressBar';
import { NetworkStatusBar } from '@/components/ui/NetworkStatusBar';
import { X } from 'lucide-react';

export function AppShell({ children }: { children: React.ReactNode }) {
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const [isCommandPaletteOpen, setIsCommandPaletteOpen] = useState(false);
  const [isHelpModalOpen, setIsHelpModalOpen] = useState(false);

  const toggleSidebar = () => setIsSidebarCollapsed((prev) => !prev);
  const toggleMobileMenu = () => setIsMobileMenuOpen((prev) => !prev);

  const router = useRouter();
  const [keySequence, setKeySequence] = useState<string>('');

  useEffect(() => {
    let timer: NodeJS.Timeout;

    const handleKeyDown = (e: KeyboardEvent) => {
      const isInput = ['INPUT', 'TEXTAREA'].includes((e.target as HTMLElement)?.tagName);

      // Hotkey: Ctrl+K or Cmd+K
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setIsCommandPaletteOpen((prev) => !prev);
        return;
      }

      // Hotkey: Shift + ?
      if (e.key === '?' && !isInput) {
        e.preventDefault();
        setIsHelpModalOpen((prev) => !prev);
        return;
      }

      // Hotkey: Esc
      if (e.key === 'Escape') {
        setIsCommandPaletteOpen(false);
        setIsHelpModalOpen(false);
        setIsMobileMenuOpen(false);
        return;
      }

      // Two-key sequence navigation (e.g. g then d)
      if (!isInput && !e.ctrlKey && !e.metaKey && !e.altKey) {
        const k = e.key.toLowerCase();
        if (keySequence === 'g') {
          if (k === 'd') {
            e.preventDefault();
            router.push('/');
          } else if (k === 's') {
            e.preventDefault();
            router.push('/schedule');
          } else if (k === 't') {
            e.preventDefault();
            router.push('/telemetry');
          } else if (k === 'c') {
            e.preventDefault();
            router.push('/configure');
          } else if (k === 'a') {
            e.preventDefault();
            router.push('/ai-scheduler');
          }
          setKeySequence('');
        } else if (k === 'g') {
          setKeySequence('g');
          clearTimeout(timer);
          timer = setTimeout(() => setKeySequence(''), 1200);
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      clearTimeout(timer);
    };
  }, [keySequence, router]);

  return (
    <div className="flex min-h-screen bg-[#f6f9fc] dark:bg-[#07080a] text-[#0d253d] dark:text-[#f4f4f6] transition-colors">
      <Suspense fallback={null}>
        <RouteProgressBar />
      </Suspense>

      {/* Desktop Navigation Sidebar (Fixed/Sticky) */}
      <div className="hidden md:block sticky top-0 h-screen shrink-0 z-30 print:hidden">
        <Sidebar isCollapsed={isSidebarCollapsed} onToggle={toggleSidebar} />
      </div>

      {/* Mobile Backdrop Navigation Drawer */}
      {isMobileMenuOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden print:hidden">
          <div
            className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm"
            onClick={() => setIsMobileMenuOpen(false)}
          />
          <div className="relative z-10 w-72 max-w-full bg-white dark:bg-slate-900 h-full shadow-2xl flex flex-col">
            <div className="p-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <span className="font-bold text-sm text-slate-900 dark:text-slate-100">Institution Navigation</span>
              <button
                onClick={() => setIsMobileMenuOpen(false)}
                className="p-1 text-slate-500 hover:text-slate-600 dark:text-slate-400 dark:hover:text-slate-200 rounded-md"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto">
              <Sidebar isCollapsed={false} onToggle={() => setIsMobileMenuOpen(false)} />
            </div>
          </div>
        </div>
      )}

      {/* Main App Workspace */}
      <div className="flex-1 flex flex-col min-w-0">
        <NetworkStatusBar />
        <div className="sticky top-0 z-20 print:hidden">
          <TopBar
            isSidebarCollapsed={isSidebarCollapsed}
            onToggleSidebar={toggleSidebar}
            onOpenCommandPalette={() => setIsCommandPaletteOpen(true)}
            onOpenHelp={() => setIsHelpModalOpen(true)}
            onToggleMobileMenu={toggleMobileMenu}
          />
        </div>
        <main className="p-2.5 sm:p-4 lg:p-5 flex-1 w-full max-w-full">{children}</main>
      </div>


      {/* Global Utilities & Modals */}
      <ToastContainer />
      <CommandPalette
        isOpen={isCommandPaletteOpen}
        onClose={() => setIsCommandPaletteOpen(false)}
      />
      <HelpModal
        isOpen={isHelpModalOpen}
        onClose={() => setIsHelpModalOpen(false)}
      />
    </div>
  );
}
