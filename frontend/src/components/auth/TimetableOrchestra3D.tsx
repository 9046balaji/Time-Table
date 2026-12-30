'use client';

import React, { useEffect, useState } from 'react';
import { Pause, Play, RotateCcw } from 'lucide-react';

// Illustrative, synthetic data only. Never used by the scheduling engine.
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'] as const;
const PERIODS = ['09:00', '10:00', '11:15', '12:15', '14:00', '15:00'] as const;

type AccentKind = 'slate' | 'violet' | 'emerald';

interface SessionTuple {
  day: number; // 0..5
  row: number; // 0..5
  span: number; // 1 or 2
  code: string;
  kind: string;
  accent: AccentKind;
}

const SESSIONS: SessionTuple[] = [
  { day: 0, row: 0, span: 1, code: 'DSA', kind: 'Lecture', accent: 'slate' },
  { day: 0, row: 2, span: 2, code: 'AI Lab', kind: 'Practical', accent: 'violet' },
  { day: 0, row: 5, span: 1, code: 'OS', kind: 'Tutorial', accent: 'slate' },

  { day: 1, row: 0, span: 1, code: 'DBMS', kind: 'Lecture', accent: 'slate' },
  { day: 1, row: 1, span: 1, code: 'Math', kind: 'Lecture', accent: 'slate' },
  { day: 1, row: 4, span: 2, code: 'Networks', kind: 'Practical', accent: 'violet' },

  { day: 2, row: 0, span: 2, code: 'ML', kind: 'Workshop', accent: 'violet' },
  { day: 2, row: 3, span: 1, code: 'SE', kind: 'Lecture', accent: 'slate' },
  { day: 2, row: 4, span: 1, code: 'CN', kind: 'Lecture', accent: 'slate' },

  { day: 3, row: 1, span: 1, code: 'OS', kind: 'Lecture', accent: 'slate' },
  { day: 3, row: 2, span: 1, code: 'Cloud', kind: 'Elective', accent: 'emerald' },
  { day: 3, row: 4, span: 2, code: 'DBMS Lab', kind: 'Practical', accent: 'violet' },

  { day: 4, row: 0, span: 1, code: 'AI', kind: 'Lecture', accent: 'slate' },
  { day: 4, row: 2, span: 1, code: 'DSA', kind: 'Tutorial', accent: 'slate' },
  { day: 4, row: 3, span: 1, code: 'Ethics', kind: 'Seminar', accent: 'emerald' },
  { day: 4, row: 5, span: 1, code: 'Math', kind: 'Lecture', accent: 'slate' },

  { day: 5, row: 0, span: 1, code: 'Project', kind: 'Review', accent: 'emerald' },
  { day: 5, row: 1, span: 1, code: 'Project', kind: 'Studio', accent: 'slate' },
  { day: 5, row: 3, span: 1, code: 'Cloud', kind: 'Lecture', accent: 'slate' },
];

type StagePhase = 'assembling' | 'reviewing' | 'ready';

const PHASE_COPY: Record<StagePhase, string> = {
  assembling: 'Assembling sample sessions',
  reviewing: 'Illustrative review sweep',
  ready: 'Sample layout ready',
};

const gridRowFor = (r: number) => r + 2 + (r >= 4 ? 1 : 0);

/**
 * Lightweight, high-DPI CSS 3D perspective animated timetable showcase.
 * Zero WebGL overhead or context-loss risk; renders strictly in normal layout
 * flow so every day, period, card, break row, and legend stays fully visible
 * and never overlaps branding, headline, or authentication controls.
 */
export default function TimetableOrchestra3D() {
  const [paused, setPaused] = useState(false);
  const [runKey, setRunKey] = useState(0);
  const [phase, setPhase] = useState<StagePhase>('assembling');
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    setReducedMotion(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setReducedMotion(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  useEffect(() => {
    if (reducedMotion) {
      setPhase('ready');
      return;
    }
    if (paused) return;
    setPhase('assembling');
    const tReview = window.setTimeout(() => setPhase('reviewing'), 1700);
    const tReady = window.setTimeout(() => setPhase('ready'), 3900);
    return () => {
      window.clearTimeout(tReview);
      window.clearTimeout(tReady);
    };
  }, [runKey, paused, reducedMotion]);

  const handleReplay = () => {
    setPaused(false);
    setRunKey((k) => k + 1);
  };

  return (
    <section
      className="ts-orchestra"
      data-paused={paused || reducedMotion}
      data-phase={phase}
      aria-label="Illustrative timetable scheduling preview"
    >
      <div className="ts-demo-heading">
        <span className="ts-phase-indicator">
          <i aria-hidden="true" />
          <span>{PHASE_COPY[phase]}</span>
        </span>
      </div>

      <div className="ts-stage" aria-hidden="true">
        <div key={runKey} className="ts-board">
          <div className="ts-board-top">
            <div>
              <b>Weekly schedule</b>
              <small>Illustrative timetable</small>
            </div>
            <span className="ts-demo-tag">Sample preview</span>
          </div>

          <div className="ts-grid">
            <span className="ts-time ts-corner" style={{ gridColumn: 1, gridRow: 1 }}>
              TIME
            </span>
            {DAYS.map((day, i) => (
              <span
                key={day}
                className="ts-day"
                style={{ gridColumn: i + 2, gridRow: 1 }}
              >
                {day}
              </span>
            ))}

            {PERIODS.map((time, r) => (
              <React.Fragment key={time}>
                <span
                  className="ts-time"
                  style={{ gridColumn: 1, gridRow: gridRowFor(r) }}
                >
                  {time}
                </span>
                {DAYS.map((day, d) => (
                  <span
                    key={`${day}-${time}`}
                    className="ts-well"
                    style={{ gridColumn: d + 2, gridRow: gridRowFor(r) }}
                  />
                ))}
              </React.Fragment>
            ))}

            <span className="ts-break" style={{ gridColumn: '2 / -1', gridRow: 6 }}>
              Lunch break · 13:15 – 14:00
            </span>

            {SESSIONS.map((s, idx) => (
              <div
                key={`${s.day}-${s.row}`}
                className={`ts-session ts-${s.accent}`}
                style={{
                  gridColumn: s.day + 2,
                  gridRow: `${gridRowFor(s.row)} / span ${s.span}`,
                  animationDelay: `${160 + idx * 55}ms`,
                }}
              >
                <strong>{s.code}</strong>
                <small>{s.kind}</small>
              </div>
            ))}

            <span className="ts-sweep" />
          </div>

          <div className="ts-board-bottom">
            <div className="ts-legend">
              <span>
                <i className="dot-slate" />
                Lectures
              </span>
              <span>
                <i className="dot-violet" />
                Practicals
              </span>
              <span>
                <i className="dot-emerald" />
                Electives
              </span>
            </div>
            <span className="ts-synthetic-note">Synthetic data only</span>
          </div>
        </div>
      </div>

      <div className="ts-demo-footer">
        <span>
          Curriculum <b>·</b> Faculty <b>·</b> Rooms
        </span>
        {!reducedMotion && (
          <div className="ts-controls">
            <button
              type="button"
              onClick={handleReplay}
              className="ts-ctrl-btn"
              aria-label="Replay timetable animation"
            >
              <RotateCcw className="h-3 w-3" aria-hidden="true" />
              Replay
            </button>
            <button
              type="button"
              onClick={() => setPaused((p) => !p)}
              aria-pressed={paused}
              className="ts-ctrl-btn"
            >
              {paused ? (
                <>
                  <Play className="h-3 w-3" aria-hidden="true" />
                  Resume motion
                </>
              ) : (
                <>
                  <Pause className="h-3 w-3" aria-hidden="true" />
                  Pause motion
                </>
              )}
            </button>
          </div>
        )}
      </div>

      <style>{orchestraStyles}</style>
    </section>
  );
}

const orchestraStyles = `
.ts-orchestra {
  --ts-ink: #f4f6fc;
  --ts-muted: #b7c0d8;
  --ts-dim: #9aa5c2;
  --ts-line: rgba(164, 180, 224, 0.16);
  --ts-violet-edge: rgba(139, 146, 255, 0.44);
  --ts-emerald-edge: rgba(74, 222, 184, 0.42);
  width: 100%;
  max-width: min(880px, 100%);
  min-width: 0;
  margin: 0;
  position: relative;
  color: var(--ts-ink);
  font-family: inherit;
  container-type: inline-size;
}
.ts-orchestra * {
  box-sizing: border-box;
}

.ts-demo-heading,
.ts-demo-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  font-size: 11px;
  color: var(--ts-muted);
  flex-wrap: wrap;
}

.ts-phase-indicator {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: #e4e9fb;
  font-weight: 600;
}
.ts-phase-indicator i {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  display: inline-block;
  background: #8b93ff;
  transition: background-color 280ms ease;
}
.ts-orchestra[data-phase='reviewing'] .ts-phase-indicator i {
  background: #a5b4fc;
}
.ts-orchestra[data-phase='ready'] .ts-phase-indicator i {
  background: #34d399;
}

.ts-illustrative-label {
  font-size: 11px;
  color: var(--ts-dim);
  letter-spacing: 0.01em;
}

.ts-stage {
  padding: clamp(10px, 2cqw, 18px) 4px clamp(10px, 2cqw, 16px);
  perspective: 1450px;
}

.ts-board {
  padding: clamp(12px, 2.5cqw, 20px);
  border-radius: 16px;
  border: 1px solid rgba(139, 146, 255, 0.24);
  background:
    radial-gradient(ellipse 80% 60% at 15% 0%, rgba(99, 102, 241, 0.14), transparent 62%),
    linear-gradient(155deg, #131b31 0%, #0b1020 72%, #090d19 100%);
  box-shadow:
    0 24px 50px -16px rgba(2, 6, 23, 0.8),
    inset 0 1px 0 rgba(255, 255, 255, 0.09);
  transform: rotateX(2deg) rotateY(-1.5deg);
  transform-origin: center;
  animation: ts-board-in 760ms cubic-bezier(0.22, 1, 0.36, 1) both;
  transition: transform 320ms cubic-bezier(0.22, 1, 0.36, 1), border-color 280ms ease;
}
.ts-board:hover {
  transform: rotateX(0.5deg) rotateY(0deg);
  border-color: rgba(139, 146, 255, 0.42);
}

.ts-board-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  margin-bottom: clamp(10px, 1.8cqw, 14px);
}
.ts-board-top b {
  display: block;
  font-size: clamp(12px, 2.1cqw, 15px);
  font-weight: 600;
  letter-spacing: -0.02em;
  color: #f4f6fc;
}
.ts-board-top small {
  display: block;
  font-size: clamp(10px, 1.5cqw, 11px);
  color: var(--ts-muted);
  margin-top: 2px;
}
.ts-demo-tag {
  font-size: 11px;
  font-weight: 500;
  color: #cfd5ff;
  border: 1px solid rgba(139, 146, 255, 0.32);
  background: rgba(99, 102, 241, 0.12);
  padding: 4px 9px;
  border-radius: 999px;
  white-space: nowrap;
}

.ts-grid {
  display: grid;
  position: relative;
  grid-template-columns: minmax(42px, 0.72fr) repeat(6, minmax(0, 1fr));
  grid-template-rows: 20px repeat(4, minmax(34px, 5.2cqw)) 19px repeat(2, minmax(34px, 5.2cqw));
  gap: 4px;
  isolation: isolate;
  overflow: hidden;
  border-radius: 10px;
}

.ts-day,
.ts-time {
  font-size: clamp(9px, 1.5cqw, 11px);
  color: var(--ts-muted);
  display: flex;
  align-items: center;
  justify-content: center;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.ts-day {
  font-weight: 600;
  color: #dce3f8;
  letter-spacing: 0.02em;
}
.ts-corner {
  font-size: 9px;
  letter-spacing: 0.08em;
  color: var(--ts-dim);
  font-weight: 600;
}

.ts-well {
  border: 1px solid rgba(155, 175, 214, 0.1);
  border-radius: 6px;
  background: rgba(8, 12, 24, 0.65);
}

.ts-break {
  font-size: 10px;
  font-weight: 500;
  letter-spacing: 0.04em;
  display: grid;
  place-items: center;
  color: #c2cce5;
  background: rgba(99, 102, 241, 0.08);
  border: 1px dashed rgba(139, 146, 255, 0.25);
  border-radius: 5px;
}

.ts-session {
  z-index: 1;
  min-width: 0;
  border-radius: 6px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 4px 6px;
  gap: 1px;
  overflow: hidden;
  animation: ts-card-in 540ms cubic-bezier(0.22, 1, 0.36, 1) both;
}
.ts-session strong {
  font-size: clamp(9px, 1.7cqw, 12px);
  font-weight: 600;
  line-height: 1.2;
  letter-spacing: -0.01em;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ts-session small {
  font-size: clamp(8px, 1.35cqw, 10px);
  line-height: 1.15;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ts-slate {
  border: 1px solid rgba(148, 163, 198, 0.24);
  background: linear-gradient(155deg, rgba(35, 46, 72, 0.94), rgba(24, 32, 52, 0.94));
  color: #eef2fc;
}
.ts-slate small {
  color: #b7c3df;
}

.ts-violet {
  border: 1px solid var(--ts-violet-edge);
  background: linear-gradient(155deg, rgba(58, 52, 134, 0.92), rgba(35, 32, 86, 0.95));
  color: #f5f4ff;
}
.ts-violet small {
  color: #c7ceff;
}

.ts-emerald {
  border: 1px solid var(--ts-emerald-edge);
  background: linear-gradient(155deg, rgba(16, 62, 56, 0.92), rgba(11, 43, 40, 0.95));
  color: #ebfff8;
}
.ts-emerald small {
  color: #9eead2;
}

.ts-sweep {
  position: absolute;
  z-index: 2;
  inset: 0 auto 0 0;
  width: 22%;
  pointer-events: none;
  background: linear-gradient(90deg, transparent, rgba(165, 180, 252, 0.16), transparent);
  transform: translateX(-120%);
  animation: ts-scan 2.4s 1.65s cubic-bezier(0.22, 1, 0.36, 1) 1 forwards;
}

.ts-board-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: clamp(10px, 1.8cqw, 14px);
  padding-top: 10px;
  border-top: 1px solid var(--ts-line);
  font-size: 11px;
  color: var(--ts-muted);
}
.ts-legend {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px;
}
.ts-legend span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.ts-legend i {
  width: 8px;
  height: 8px;
  border-radius: 3px;
  display: inline-block;
}
.ts-legend .dot-slate {
  background: #64748b;
  border: 1px solid rgba(203, 213, 225, 0.4);
}
.ts-legend .dot-violet {
  background: #6366f1;
  border: 1px solid rgba(165, 180, 252, 0.6);
}
.ts-legend .dot-emerald {
  background: #10b981;
  border: 1px solid rgba(110, 231, 183, 0.55);
}
.ts-synthetic-note {
  font-size: 10px;
  color: var(--ts-dim);
}

.ts-demo-footer b {
  font-weight: 400;
  color: var(--ts-dim);
  margin: 0 3px;
}
.ts-controls {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.ts-ctrl-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid var(--ts-line);
  border-radius: 7px;
  padding: 5px 9px;
  color: #dce3f6;
  font: inherit;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 180ms ease, background-color 180ms ease;
}
.ts-ctrl-btn:hover {
  border-color: rgba(165, 180, 252, 0.55);
  background: rgba(99, 102, 241, 0.1);
}
.ts-ctrl-btn:focus-visible {
  outline: 2px solid #a5b4fc;
  outline-offset: 2px;
}

.ts-orchestra[data-paused='true'] .ts-board,
.ts-orchestra[data-paused='true'] .ts-session,
.ts-orchestra[data-paused='true'] .ts-sweep {
  animation-play-state: paused !important;
}

@keyframes ts-board-in {
  from {
    opacity: 0.45;
    transform: rotateX(5deg) rotateY(-3deg) translateY(8px);
  }
  to {
    opacity: 1;
    transform: rotateX(2deg) rotateY(-1.5deg);
  }
}
@keyframes ts-card-in {
  from {
    opacity: 0.1;
    transform: translateY(-7px) scale(0.94);
  }
  to {
    opacity: 1;
    transform: none;
  }
}
@keyframes ts-scan {
  0% {
    transform: translateX(-120%);
    opacity: 0;
  }
  20% {
    opacity: 1;
  }
  80% {
    opacity: 1;
  }
  100% {
    transform: translateX(520%);
    opacity: 0;
  }
}

@media (max-height: 920px) {
  .ts-board {
    padding: clamp(10px, 1.8cqw, 16px);
  }
  .ts-board-top {
    margin-bottom: 10px;
  }
  .ts-board-bottom {
    margin-top: 10px;
    padding-top: 8px;
  }
  .ts-grid {
    grid-template-rows: 19px repeat(4, minmax(36px, 4.4cqw)) 17px repeat(2, minmax(36px, 4.4cqw));
    gap: 4px;
  }
  .ts-stage {
    padding: 8px 4px;
  }
}

@media (max-height: 800px) {
  .ts-board {
    padding: 12px 14px;
  }
  .ts-board-top {
    margin-bottom: 8px;
  }
  .ts-board-bottom {
    margin-top: 8px;
    padding-top: 7px;
  }
  .ts-grid {
    grid-template-rows: 18px repeat(4, 34px) 16px repeat(2, 34px);
    gap: 3px;
  }
  .ts-session {
    padding: 3px 6px;
  }
  .ts-session strong {
    font-size: 11px;
  }
  .ts-session small {
    font-size: 9px;
  }
  .ts-stage {
    padding: 6px 2px;
  }
  .ts-board-top small,
  .ts-synthetic-note {
    display: none;
  }
}

@media (max-height: 760px) {
  .ts-grid {
    grid-template-rows: 18px repeat(4, 30px) 15px repeat(2, 30px);
  }
  .ts-session:not(.ts-violet) small {
    display: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .ts-orchestra * {
    animation: none !important;
    transition: none !important;
  }
  .ts-board {
    transform: none !important;
  }
  .ts-sweep {
    display: none !important;
  }
}
`;
