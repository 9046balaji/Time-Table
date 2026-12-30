'use client';

import { useId, useState, type ReactNode } from 'react';
import { ChevronDown, Sliders } from 'lucide-react';

export function AdvancedDiagnostics({
  title = 'Advanced diagnostics',
  children,
  defaultOpen = false,
  compact = false,
}: {
  title?: string;
  children: ReactNode;
  defaultOpen?: boolean;
  compact?: boolean;
}) {
  const [isOpen, setIsOpen] = useState(defaultOpen);
  return (
    <div className="rounded-2xl border border-border bg-card overflow-hidden shadow-2xs transition-all">
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        aria-expanded={isOpen}
        className={`w-full flex items-center justify-between ${compact ? 'px-3 py-2' : 'px-4 py-3'} bg-muted/40 hover:bg-muted/70 text-left text-xs font-bold text-foreground transition-colors cursor-pointer select-none`}
      >
        <span className="flex items-center gap-2">
          <Sliders className="w-3.5 h-3.5 text-primary shrink-0" />
          <span>{title}</span>
        </span>
        <ChevronDown
          className={`w-4 h-4 text-muted-foreground transition-transform duration-200 ${
            isOpen ? 'rotate-180' : ''
          }`}
        />
      </button>
      {isOpen && (
        <div className={`${compact ? 'p-3' : 'p-4'} border-t border-border animate-in fade-in duration-150 space-y-3`}>
          {children}
        </div>
      )}
    </div>
  );
}

export function WorkspaceHeading({
  title,
  description,
  children,
  compact = false,
}: {
  title: string;
  description: string;
  children?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div className={`flex flex-col sm:flex-row sm:items-center justify-between ${compact ? 'gap-2 pb-2 studio-workspace-heading-compact' : 'gap-3 pb-3'} border-b border-border`}>
      <div>
        <h2 className="text-base sm:text-lg font-black text-foreground tracking-tight">{title}</h2>
        <p className="text-xs text-muted-foreground mt-0.5">{description}</p>
      </div>
      {children && <div className="flex items-center gap-2 flex-wrap">{children}</div>}
    </div>
  );
}

export function EntitySelect({
  label,
  value,
  options,
  onChange,
  disabled = false,
  compact = false,
  grow = false,
}: {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
  disabled?: boolean;
  compact?: boolean;
  grow?: boolean;
}) {
  const id = useId();
  return (
    <div className={`flex flex-col ${compact ? 'gap-1' : 'gap-1.5'} ${grow ? 'flex-1 min-w-[170px]' : 'w-auto min-w-[125px] max-w-[260px]'}`}>
      <label htmlFor={id} className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground whitespace-nowrap">
        {label}
      </label>
      <select
        id={id}
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled}
        className={`w-full bg-card border border-border text-foreground rounded-xl ${compact ? 'min-h-9 px-2.5 py-1' : 'min-h-[38px] px-3 py-1.5'} text-xs font-bold shadow-2xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer`}
      >
        {!options.length && <option value="">No options available</option>}
        {options.map((option) => (
          <option key={option.value} value={option.value} className="bg-card text-foreground font-semibold">
            {option.label}
          </option>
        ))}
      </select>
    </div>
  );
}

export function WorkflowSteps({ steps, current }: { steps: string[]; current: number }) {
  return (
    <ol
      className="flex items-center gap-3 sm:gap-6 flex-wrap py-2 text-xs text-muted-foreground list-none m-0"
      aria-label="Workflow progress"
    >
      {steps.map((step, index) => {
        const isCurrent = index === current;
        const isPast = index < current;
        return (
          <li
            key={step}
            aria-current={isCurrent ? 'step' : undefined}
            className={`flex items-center gap-2 font-bold ${
              isCurrent ? 'text-primary' : isPast ? 'text-foreground' : 'text-muted-foreground/70'
            }`}
          >
            <span
              className={`w-5 h-5 rounded-full flex items-center justify-center text-[11px] font-extrabold border ${
                isCurrent
                  ? 'border-primary bg-primary/10 text-primary'
                  : isPast
                  ? 'border-emerald-500 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400'
                  : 'border-border bg-muted text-muted-foreground'
              }`}
            >
              {index + 1}
            </span>
            <span>{step}</span>
          </li>
        );
      })}
    </ol>
  );
}
