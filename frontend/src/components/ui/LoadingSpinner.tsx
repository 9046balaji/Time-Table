'use client';

import React, { useState, useEffect } from 'react';
import { Loader2, Sparkles, Cpu } from 'lucide-react';

interface LoadingSpinnerProps {
  size?: 'sm' | 'md' | 'lg';
  label?: string;
  rotatingMessages?: boolean;
  className?: string;
}

const DEFAULT_MESSAGES = [
  'Evaluating 15 Hard Constraints with CP-SAT...',
  'Analyzing venue suitability & GPU lab availability...',
  'Checking faculty daily teaching fatigue caps...',
  'Optimizing 44 student section quotas...',
  'Filtering IoT room telemetry with 1D Kalman filter...',
  'Resolving baseline physical room clashes...',
];

export function LoadingSpinner({
  size = 'md',
  label,
  rotatingMessages = false,
  className = '',
}: LoadingSpinnerProps) {
  const [msgIndex, setMsgIndex] = useState(0);

  useEffect(() => {
    if (!rotatingMessages) return;
    const interval = setInterval(() => {
      setMsgIndex((prev) => (prev + 1) % DEFAULT_MESSAGES.length);
    }, 2400);
    return () => clearInterval(interval);
  }, [rotatingMessages]);

  const sizeClasses = {
    sm: 'w-4 h-4',
    md: 'w-6 h-6',
    lg: 'w-10 h-10',
  };

  const currentText = label || (rotatingMessages ? DEFAULT_MESSAGES[msgIndex] : 'Loading data...');

  return (
    <div className={`flex flex-col items-center justify-center gap-3 p-4 text-center ${className}`}>
      <div className="relative flex items-center justify-center">
        <div className="absolute inset-0 rounded-full bg-blue-500/10 dark:bg-blue-400/10 animate-ping duration-1000" />
        <Loader2 className={`${sizeClasses[size]} text-blue-600 dark:text-blue-400 animate-spin relative z-10`} />
      </div>
      {currentText && (
        <p className="text-xs font-medium text-slate-600 dark:text-slate-400 animate-in fade-in duration-300 max-w-sm">
          {currentText}
        </p>
      )}
    </div>
  );
}
