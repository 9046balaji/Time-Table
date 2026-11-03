'use client';

import { useId, type ReactNode } from 'react';

export function AdvancedDiagnostics({ title = 'Advanced diagnostics', children }: { title?: string; children: ReactNode }) {
  return <details className="studio-disclosure"><summary>{title}</summary><div className="studio-disclosure-body">{children}</div></details>;
}

export function WorkspaceHeading({ title, description, children }: { title: string; description: string; children?: ReactNode }) {
  return <div className="studio-workspace-heading"><div><h2>{title}</h2><p>{description}</p></div>{children}</div>;
}

export function EntitySelect({ label, value, options, onChange, disabled = false }: {
  label: string; value: string; options: { value: string; label: string }[]; onChange: (value: string) => void; disabled?: boolean;
}) {
  const id = useId();
  return <label className="studio-field" htmlFor={id}><span>{label}</span><select id={id} aria-label={label} value={value} onChange={e => onChange(e.target.value)} disabled={disabled}>
    {!options.length && <option value="">No options available</option>}
    {options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
  </select></label>;
}

export function WorkflowSteps({ steps, current }: { steps: string[]; current: number }) {
  return <ol className="studio-steps" aria-label="Workflow progress">{steps.map((step, index) => <li key={step} aria-current={index === current ? 'step' : undefined}><span>{index + 1}</span>{step}</li>)}</ol>;
}
