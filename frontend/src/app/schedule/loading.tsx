import React from 'react';

export default function ScheduleLoading() {
  return (
    <div className="space-y-4 animate-pulse p-1">
      {/* Schedule Top Controls Skeleton */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-card border border-border rounded-2xl p-4 shadow-xs">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-primary/10" />
          <div className="space-y-1.5">
            <div className="h-4 w-44 bg-muted rounded" />
            <div className="h-3 w-64 bg-muted/60 rounded" />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="h-9 w-48 bg-muted rounded-xl" />
          <div className="h-9 w-32 bg-muted rounded-xl" />
          <div className="h-9 w-28 bg-primary/20 rounded-xl" />
        </div>
      </div>

      {/* Grid Wireframe (6 Days x 8 Periods) */}
      <div className="bg-card border border-border rounded-2xl p-4 shadow-xs overflow-x-auto">
        <div className="min-w-[850px] space-y-2">
          {/* Header row: Day + 8 periods */}
          <div className="grid grid-cols-9 gap-2 pb-3 border-b border-border">
            <div className="h-8 bg-muted rounded-lg" />
            {[1, 2, 3, 4, 5, 6, 7, 8].map((p) => (
              <div key={p} className="h-8 bg-muted/70 rounded-lg" />
            ))}
          </div>

          {/* 6 Day Rows */}
          {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((day) => (
            <div key={day} className="grid grid-cols-9 gap-2 py-1">
              <div className="h-20 bg-muted/50 rounded-xl flex items-center justify-center font-bold text-xs text-muted-foreground/40">
                {day}
              </div>
              {[1, 2, 3, 4, 5, 6, 7, 8].map((p) => (
                <div
                  key={p}
                  className="h-20 bg-muted/30 border border-border/60 rounded-xl p-2 space-y-1.5"
                >
                  <div className="h-3 w-14 bg-muted rounded" />
                  <div className="h-2.5 w-18 bg-muted/70 rounded" />
                  <div className="h-2 w-10 bg-muted/50 rounded" />
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
