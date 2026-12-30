'use client';

import React, { useEffect, useRef } from 'react';
import { motion } from 'motion/react';
import { AlertTriangle, X } from 'lucide-react';
import {
  UI_CARD,
  UI_PRIMARY_BTN,
  UI_SECONDARY_BTN,
} from '@/components/onboarding/onboardingPresets';

export type StatusTone = 'neutral' | 'info' | 'success' | 'warning' | 'danger' | 'indigo';

const TONE_CLASSES: Record<StatusTone, string> = {
  neutral:
    'border-slate-200 bg-slate-100 text-slate-700 dark:border-[#2c303a] dark:bg-[#1a1d24] dark:text-slate-300',
  info:
    'border-sky-200 bg-sky-50 text-sky-800 dark:border-sky-500/30 dark:bg-sky-500/15 dark:text-sky-200',
  success:
    'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-200',
  warning:
    'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-200',
  danger:
    'border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-200',
  indigo:
    'border-[#533afd]/25 bg-[#533afd]/10 text-[#4328e0] dark:border-[#7865ff]/35 dark:bg-[#533afd]/20 dark:text-[#b4a8ff]',
};

const ICON_TILE_CLASSES: Record<StatusTone, string> = {
  neutral: 'bg-slate-100 text-slate-600 dark:bg-[#1a1d24] dark:text-slate-300',
  info: 'bg-sky-50 text-sky-700 dark:bg-sky-500/15 dark:text-sky-300',
  success: 'bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300',
  warning: 'bg-amber-50 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300',
  danger: 'bg-rose-50 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300',
  indigo: 'bg-[#533afd]/10 text-[#533afd] dark:bg-[#533afd]/20 dark:text-[#a89aff]',
};

const STATUS_TONE_MAP: Record<string, StatusTone> = {
  DRAFT: 'neutral',
  SUBMITTED: 'info',
  LOCKED: 'success',
  UNLOCK_REQUESTED: 'warning',
  APPROVED_FOR_EDIT: 'indigo',
  REJECTED: 'danger',
  PROPOSED: 'info',
  REVIEWED: 'indigo',
  APPROVED: 'success',
  REVOKED: 'danger',
  SUPERSEDED: 'neutral',
};

export function statusToneFor(status: string): StatusTone {
  return STATUS_TONE_MAP[String(status || '').toUpperCase()] || 'neutral';
}

export function StatusPill({
  label,
  tone,
  icon,
}: {
  label: string;
  tone?: StatusTone;
  icon?: React.ReactNode;
}) {
  const resolved = tone || statusToneFor(label);
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium leading-4 ${TONE_CLASSES[resolved]}`}
    >
      {icon}
      {label}
    </span>
  );
}

export function KpiTile({
  label,
  value,
  hint,
  icon,
  tone = 'indigo',
  active = false,
  onClick,
}: {
  label: string;
  value: string | number;
  hint?: string;
  icon: React.ReactNode;
  tone?: StatusTone;
  active?: boolean;
  onClick?: () => void;
}) {
  const content = (
    <div className="flex items-start justify-between gap-3">
      <div className="min-w-0">
        <span className="block text-[12px] font-medium text-slate-600 dark:text-slate-400">
          {label}
        </span>
        <strong className="mt-1 block text-2xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-slate-50">
          {value}
        </strong>
        {hint && (
          <span className="mt-1 block truncate text-[11px] text-slate-600 dark:text-slate-400">
            {hint}
          </span>
        )}
      </div>
      <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${ICON_TILE_CLASSES[tone]}`}>
        {icon}
      </div>
    </div>
  );

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        aria-pressed={active}
        className={`${UI_CARD} w-full p-4 text-left transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]/50 ${
          active
            ? 'border-[#533afd] ring-1 ring-[#533afd]/25 dark:border-[#7865ff] dark:ring-[#7865ff]/30'
            : 'hover:border-slate-300 dark:hover:border-[#343944]'
        }`}
      >
        {content}
      </button>
    );
  }
  return <div className={`${UI_CARD} p-4`}>{content}</div>;
}

/**
 * Wraps decorative Recharts SVGs so nested tabindex="0" nodes produced by
 * Recharts never trigger axe-core aria-hidden-focus violations.
 */
export function ChartFrame({
  className = '',
  children,
}: {
  className?: string;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.setAttribute('inert', '');
    el.setAttribute('aria-hidden', 'true');
    const nodes = el.querySelectorAll('[tabindex]');
    nodes.forEach((n) => n.setAttribute('tabindex', '-1'));
  });
  return (
    <div ref={ref} tabIndex={-1} className={className}>
      {children}
    </div>
  );
}

export const GOV_CONTROL =
  'h-9 px-3 py-1.5 rounded-lg border border-slate-300/80 dark:border-[#2b2f38] bg-white dark:bg-[#0a0c0f] text-slate-900 dark:text-slate-100 placeholder:text-slate-500 dark:placeholder:text-slate-400 text-[13px] leading-5 transition-colors hover:border-slate-400/80 dark:hover:border-[#3b404c] focus-visible:outline-none focus-visible:border-[#533afd] focus-visible:ring-2 focus-visible:ring-[#533afd]/20 disabled:opacity-50 disabled:cursor-not-allowed motion-reduce:transition-none';

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  confirmTone = 'primary',
  busy = false,
  onConfirm,
  onCancel,
  children,
}: {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  confirmTone?: 'primary' | 'danger' | 'success';
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  children?: React.ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onCancel();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, busy, onCancel]);

  if (!open) return null;
  const confirmCls =
    confirmTone === 'danger'
      ? 'inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-[13px] font-medium transition-colors disabled:opacity-45 cursor-pointer'
      : confirmTone === 'success'
      ? 'inline-flex items-center justify-center gap-1.5 h-9 px-3.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-[13px] font-medium transition-colors disabled:opacity-45 cursor-pointer'
      : UI_PRIMARY_BTN;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/55 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="gov-confirm-title"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onCancel();
      }}
    >
      <motion.div
        initial={{ opacity: 0, scale: 0.97, y: 6 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        transition={{ duration: 0.16 }}
        className={`${UI_CARD} w-full max-w-md p-5 shadow-xl`}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <div
              className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${
                confirmTone === 'danger'
                  ? ICON_TILE_CLASSES.danger
                  : confirmTone === 'success'
                  ? ICON_TILE_CLASSES.success
                  : ICON_TILE_CLASSES.indigo
              }`}
            >
              <AlertTriangle className="h-4 w-4" />
            </div>
            <div>
              <h3
                id="gov-confirm-title"
                className="text-[15px] font-semibold text-slate-900 dark:text-slate-50"
              >
                {title}
              </h3>
              <p className="mt-1 text-[13px] leading-5 text-slate-600 dark:text-slate-400">
                {description}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            aria-label="Close dialog"
            className="rounded-md p-1 text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-[#1a1d24] dark:hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        {children && <div className="mt-4">{children}</div>}
        <div className="mt-5 flex items-center justify-end gap-2">
          <button type="button" onClick={onCancel} disabled={busy} className={UI_SECONDARY_BTN}>
            Cancel
          </button>
          <button type="button" onClick={onConfirm} disabled={busy} className={confirmCls}>
            {busy ? 'Working…' : confirmLabel}
          </button>
        </div>
      </motion.div>
    </div>
  );
}

export function downloadFile(filename: string, content: string, mimeType: string): void {
  if (typeof window === 'undefined') return;
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function toCsv(headers: string[], rows: Array<Array<unknown>>): string {
  const esc = (v: unknown) => {
    const s = String(v ?? '');
    if (/[",\n\r]/.test(s)) return `"${s.replaceAll('"', '""')}"`;
    return s;
  };
  return [headers.map(esc).join(','), ...rows.map((r) => r.map(esc).join(','))].join('\n');
}
