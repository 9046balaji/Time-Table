'use client';

import React from 'react';

interface VfstrLogoProps {
  className?: string;
  size?: number;
}

export function VfstrLogo({ className = 'w-10 h-10', size = 40 }: VfstrLogoProps) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 200 200"
      width={size}
      height={size}
      className={`shrink-0 ${className}`}
      aria-label="VFSTR Official Emblem"
    >
      <defs>
        <clipPath id="vfstrCircleClip">
          <circle cx="100" cy="100" r="96" />
        </clipPath>
      </defs>

      <g clipPath="url(#vfstrCircleClip)">
        {/* Purple Background */}
        <rect width="200" height="200" fill="#715498" />

        {/* 5 White Underlay Bars */}
        <g stroke="#FFFFFF" strokeWidth="36" strokeLinecap="butt">
          <line x1="100" y1="100" x2="100" y2="205" />
          <line x1="100" y1="100" x2="-5" y2="134" />
          <line x1="100" y1="100" x2="35" y2="-10" />
          <line x1="100" y1="100" x2="165" y2="-10" />
          <line x1="100" y1="100" x2="205" y2="134" />
        </g>

        {/* 5 Royal Blue Spokes */}
        <g stroke="#004F9E" strokeWidth="22" strokeLinecap="butt">
          <line x1="100" y1="100" x2="100" y2="205" />
          <line x1="100" y1="100" x2="-5" y2="134" />
          <line x1="100" y1="100" x2="35" y2="-10" />
          <line x1="100" y1="100" x2="165" y2="-10" />
          <line x1="100" y1="100" x2="205" y2="134" />
        </g>

        {/* Center Blue Outer Hub Ring */}
        <circle cx="100" cy="100" r="28" fill="#004F9E" />

        {/* Center White Hub Disc */}
        <circle cx="100" cy="100" r="20" fill="#FFFFFF" />

        {/* Center Sky-Blue Star */}
        <polygon
          points="100,84.5 103.64,95 114.74,95.2 105.9,101.9 109.11,112.5 100,106.2 90.89,112.5 94.1,101.9 85.26,95.2 96.36,95"
          fill="#00A0E9"
        />
      </g>
    </svg>
  );
}
