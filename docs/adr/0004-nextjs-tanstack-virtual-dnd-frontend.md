# ADR-0004: Next.js 14 App Router, TanStack Virtual, and dnd-kit for High-Density Grid

**Date**: 2026-09-22  
**Status**: accepted  
**Deciders**: Frontend Architect, UI/UX Lead, Product Manager  

## Context
Rendering a department-wide weekly timetable (44 sections × 6 days × 8 periods = 2,112 discrete cells) with live clash highlights, drag-and-drop reassignment, multi-faculty tooltips, and real-time WebSocket agent traces causes severe DOM bloat and UI stutter when rendered naively in React. Standard tables freeze during fast scrolling or drag operations.

## Decision
We adopt:
1. **Next.js 14 App Router with React Server Components (RSC)**: Server-side data fetching for initial schedule states and metadata; client components isolated to interactive panels.
2. **TanStack Virtual (`@tanstack/react-virtual`)**: Virtualized DOM windowing rendering only currently visible sections and periods, maintaining a stable 60 FPS under extensive schedules.
3. **dnd-kit (`@dnd-kit/core`)**: Modular, lightweight, highly accessible drag-and-drop toolkit supporting collision detection algorithms, touch support, and screen reader announcements.
4. **TailwindCSS & Design Tokens**: Strict CSS variables referencing `design-system/tokens.css` with WCAG AA compliance (contrast ratio $\ge 4.5:1$).

## Alternatives Considered

### Alternative 1: Traditional Full-DOM Table Rendering (HTML `<table>`)
- **Pros**: Simple implementation; native browser table styling.
- **Cons**: 2,000+ interactive cells with tooltips and drag handlers cause noticeable layout lag (TTI > 2.5s, scroll jank).
- **Why not**: Degrades user experience for academic coordinators who frequently switch between section and faculty views.

### Alternative 2: React Beautiful DnD
- **Pros**: Well-known library with smooth out-of-the-box animations.
- **Cons**: Deprecated by Atlassian; does not support virtualized containers cleanly; lacks modern accessibility APIs.
- **Why not**: Maintenance liability; incompatibility with TanStack Virtual grids.

## Consequences

### Positive
- Constant DOM node footprint (<150 elements rendered simultaneously) regardless of total department section count.
- Smooth drag-and-drop operations with immediate conflict preview and snap-to-grid behavior.
- Full responsive support: full 2D grid on desktop ($\ge 768\text{px}$) and collapsable day accordion on mobile devices.

### Negative
- Virtualized lists require fixed or predictable cell height/width calculations.
- Drag-and-drop across virtualized boundaries requires coordinate translation.

### Risks & Mitigations
- **Risk**: Dropping an item onto an unrendered virtualized slot.  
  **Mitigation**: Scroll target into view upon active drag hover, or provide keyboard-accessible modal slot selection as a direct alternative.
