'use client';

import React, { useEffect, useState } from 'react';
import { getActiveInstitutionMeta, INSTITUTION_CHANGE_EVENT } from '@/lib/institutionsApi';
import { AUTH_STATE_EVENT } from '@/lib/auth';

interface VfstrLogoProps {
  className?: string;
  size?: number;
  ariaLabel?: string;
  label?: string;
}

function deriveMonogram(shortName?: string | null, fullName?: string | null): string {
  const raw = (shortName || fullName || 'TS').trim();
  const parts = raw.split(/[\s\-_]+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0] || ''}${parts[1][0] || ''}`.toUpperCase();
  }
  return raw.slice(0, 2).toUpperCase() || 'TS';
}

function isSafeLogoUrl(url?: string | null): url is string {
  if (!url) return false;
  const trimmed = url.trim();
  return trimmed.startsWith('https://') || trimmed.startsWith('http://') || trimmed.startsWith('/');
}

export function VfstrLogo({
  className = 'w-10 h-10',
  size = 40,
  ariaLabel = 'Institution Emblem',
  label,
}: VfstrLogoProps) {
  const [monogram, setMonogram] = useState<string>(label ? deriveMonogram(label) : 'TS');
  const [logoUrl, setLogoUrl] = useState<string | null>(null);
  const [logoFailed, setLogoFailed] = useState<boolean>(false);

  useEffect(() => {
    if (label) {
      setMonogram(deriveMonogram(label));
      setLogoUrl(null);
      setLogoFailed(false);
      return;
    }
    const sync = () => {
      const meta = getActiveInstitutionMeta();
      setMonogram(deriveMonogram(meta?.short_name, meta?.name));
      const nextUrl = isSafeLogoUrl(meta?.logo_url) ? meta.logo_url.trim() : null;
      setLogoUrl(nextUrl);
      setLogoFailed(false);
    };
    sync();
    window.addEventListener(INSTITUTION_CHANGE_EVENT, sync);
    window.addEventListener(AUTH_STATE_EVENT, sync);
    return () => {
      window.removeEventListener(INSTITUTION_CHANGE_EVENT, sync);
      window.removeEventListener(AUTH_STATE_EVENT, sync);
    };
  }, [label]);

  if (logoUrl && !logoFailed) {
    return (
      /* eslint-disable-next-line @next/next/no-img-element */
      <img
        src={logoUrl}
        alt={ariaLabel}
        width={size}
        height={size}
        onError={() => setLogoFailed(true)}
        className={`shrink-0 rounded-xl object-contain ${className}`}
      />
    );
  }

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 100 100"
      width={size}
      height={size}
      className={`shrink-0 ${className}`}
      aria-label={ariaLabel}
      role="img"
    >
      <defs>
        <linearGradient id="tenantEmblemGrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#4f46e5" />
          <stop offset="100%" stopColor="#0f766e" />
        </linearGradient>
      </defs>
      <rect x="4" y="4" width="92" height="92" rx="22" fill="url(#tenantEmblemGrad)" />
      <rect x="10" y="10" width="80" height="80" rx="17" fill="none" stroke="rgba(255,255,255,0.28)" strokeWidth="2.5" />
      <text
        x="50"
        y="53"
        textAnchor="middle"
        dominantBaseline="middle"
        fill="#FFFFFF"
        fontSize="36"
        fontWeight="800"
        fontFamily="system-ui, -apple-system, sans-serif"
        letterSpacing="1"
      >
        {monogram}
      </text>
    </svg>
  );
}
