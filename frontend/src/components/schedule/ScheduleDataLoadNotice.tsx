'use client';

import { RefreshCw } from 'lucide-react';

export function ScheduleDataLoadNotice({
  resources,
  onRetry,
}: {
  resources: string[];
  onRetry: () => void;
}) {
  if (resources.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm text-foreground" role="alert">
      <div>
        <p className="font-semibold">Some schedule data could not be loaded.</p>
        <p className="text-xs text-muted-foreground">
          Failed resources: {resources.join(', ')}. Empty results are not confirmed; retry after the service is available.
        </p>
      </div>
      <button
        type="button"
        onClick={onRetry}
        className="inline-flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 text-xs font-semibold hover:bg-muted"
      >
        <RefreshCw className="h-3.5 w-3.5" />
        Retry loading
      </button>
    </div>
  );
}
