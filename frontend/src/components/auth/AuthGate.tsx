'use client';

import { Fragment, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import dynamic from 'next/dynamic';
import { motion, useReducedMotion } from 'motion/react';
import {
  AlertCircle,
  ArrowRight,
  Eye,
  EyeOff,
  LoaderCircle,
  LockKeyhole,
  Mail,
  ShieldCheck,
} from 'lucide-react';
import { authenticatedFetch, clearAuthToken, fetchCurrentUser, getAuthToken, setAuthToken, AUTH_STATE_EVENT } from '@/lib/auth';
import { getApiBaseUrl } from '@/lib/api';
import { clearTenantScopedSelections } from '@/lib/persistence';
import { setActiveInstitutionMeta } from '@/lib/institutionsApi';
import { useAppStore } from '@/lib/store';
import { VfstrLogo } from '@/components/ui/VfstrLogo';

const TimetableOrchestra3D = dynamic(
  () => import('@/components/auth/TimetableOrchestra3D'),
  { ssr: false },
);

type GateState = 'checking' | 'signed-out' | 'signed-in';
type LoginResponse = { access_token: string };

async function getErrorDetail(response: Response): Promise<string | null> {
  try {
    const payload: unknown = await response.json();
    if (payload && typeof payload === 'object' && 'detail' in payload) {
      const detail = (payload as { detail?: unknown }).detail;
      return typeof detail === 'string' ? detail : null;
    }
  } catch {
    // A non-JSON proxy error gets the generic message below.
  }
  return null;
}

export function AuthGate({ children }: { children: ReactNode }) {
  const prefersReduced = useReducedMotion();
  const [gateState, setGateState] = useState<GateState>('checking');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [sessionGeneration, setSessionGeneration] = useState(0);
  const lastAuthToken = useRef<string | null>(null);
  const verificationGeneration = useRef(0);
  const errorRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    lastAuthToken.current = getAuthToken();
    const verifyCurrentSession = (token: string | null) => {
      const requestGeneration = ++verificationGeneration.current;
      if (!token) {
        setGateState('signed-out');
        return;
      }
      void fetchCurrentUser(getApiBaseUrl())
        .then((response) => {
          if (!active || requestGeneration !== verificationGeneration.current || getAuthToken() !== token) return;
          setGateState(response.ok ? 'signed-in' : 'signed-out');
        })
        .catch(() => {
          if (!active || requestGeneration !== verificationGeneration.current || getAuthToken() !== token) return;
          setGateState('signed-out');
        });
    };
    const handleAuthStateChange = () => {
      const nextToken = getAuthToken();
      if (nextToken !== lastAuthToken.current) {
        lastAuthToken.current = nextToken;
        clearTenantScopedSelections();
        useAppStore.getState().clearTenantScopedSelectionState();
        setActiveInstitutionMeta(null);
        setSessionGeneration((current) => current + 1);
        setGateState(nextToken ? 'checking' : 'signed-out');
        verifyCurrentSession(nextToken);
      }
    };

    window.addEventListener(AUTH_STATE_EVENT, handleAuthStateChange);
    verifyCurrentSession(lastAuthToken.current);

    return () => {
      active = false;
      verificationGeneration.current += 1;
      window.removeEventListener(AUTH_STATE_EVENT, handleAuthStateChange);
    };
  }, []);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError('');

    try {
      const response = await fetch(`${getApiBaseUrl()}/api/v1/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: username.trim(), password }),
        cache: 'no-store',
      });

      if (!response.ok) {
        const detail = await getErrorDetail(response);
        if (response.status === 401) {
          throw new Error('Sign-in was rejected. Check your username and password, then try again.');
        }
        throw new Error(detail || 'The sign-in service could not complete your request. Try again.');
      }

      const payload: unknown = await response.json();
      const token = payload && typeof payload === 'object' && 'access_token' in payload
        ? (payload as LoginResponse).access_token
        : null;
      if (typeof token !== 'string' || !token) {
        throw new Error('The sign-in service returned an invalid session. Try again.');
      }

      setAuthToken(token);
      const profileResponse = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/auth/me`, { cache: 'no-store' });
      if (!profileResponse.ok) {
        clearAuthToken();
        throw new Error('Your session could not be verified. Please sign in again.');
      }

      setPassword('');
      setGateState('signed-in');
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : 'Unable to sign in. Check the connection and try again.');
      window.requestAnimationFrame(() => errorRef.current?.focus());
    } finally {
      setSubmitting(false);
    }
  }

  if (gateState === 'checking') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#06070a] px-4 text-zinc-200">
        <div role="status" className="flex items-center gap-3 text-sm font-medium">
          <LoaderCircle aria-hidden="true" className="h-4 w-4 animate-spin text-indigo-400" />
          Verifying your session…
        </div>
      </div>
    );
  }

  if (gateState === 'signed-in') {
    return <Fragment key={sessionGeneration}>{children}</Fragment>;
  }

  return (
    <main className="grid min-h-screen w-full grid-cols-1 bg-[#06070a] text-zinc-100 lg:grid-cols-12 selection:bg-indigo-500 selection:text-white">
      {/* LEFT STAGE: Brand + Editorial Headline + Animated Weekly Timetable Board */}
      <aside className="relative hidden overflow-hidden border-r border-white/[0.07] bg-[#090d17] lg:col-span-7 lg:flex lg:flex-col lg:justify-center gap-5 xl:gap-7 p-8 xl:p-12">
        {/* Ambient midnight-navy + violet radial glow */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_65%_58%_at_28%_55%,rgba(88,92,190,0.22),rgba(9,13,23,0)_68%)]"
        />

        {/* 1. Brand Header */}
        <div className="relative z-10 flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-indigo-400/35 bg-[#1b2144] p-2">
            <VfstrLogo className="h-5 w-5" ariaLabel="Platform Emblem" />
          </div>
          <div>
            <p className="text-[15px] font-semibold tracking-tight text-zinc-50 leading-tight">
              Campus Scheduler
            </p>
            <p className="text-[12px] text-[#a9b3c8]">Academic scheduling platform</p>
          </div>
        </div>

        {/* 2. Headline Region (completely separated above timetable) */}
        <div className="relative z-10 max-w-xl">
          <h2 className="text-[36px] xl:text-[46px] font-semibold tracking-[-0.035em] text-[#f4f6fc] leading-[1.06]">
            Every campus.
            <span className="block text-[#aeb7ff]">Perfectly in sync.</span>
          </h2>
          <p className="mt-2.5 text-[14px] leading-6 text-[#a9b3c8]">
            Bring curriculum, faculty and campus resources together in one scheduling workspace.
          </p>
        </div>

        {/* 3. Animated Timetable Region (in-flow, zero overlap) */}
        <div className="relative z-10">
          <TimetableOrchestra3D />
        </div>
      </aside>

      {/* RIGHT COLUMN: Clean Seamless Midnight Sign-In Panel */}
      <div className="relative flex min-h-screen flex-col items-center justify-center bg-[#0b0f1b] px-6 py-12 lg:col-span-5">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_75%_55%_at_65%_0%,rgba(88,92,190,0.16),transparent_65%)]"
        />

        <motion.section
          initial={prefersReduced ? false : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.38, ease: [0.22, 1, 0.36, 1] }}
          className="relative z-10 w-full max-w-[380px]"
        >
          {/* Mobile Brand Header */}
          <div className="mb-7 flex items-center gap-3 lg:hidden">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-indigo-400/35 bg-[#1b2144] p-2">
              <VfstrLogo className="h-5 w-5" ariaLabel="Platform Emblem" />
            </div>
            <div>
              <p className="text-sm font-semibold text-zinc-100">Campus Scheduler</p>
              <p className="text-xs text-[#a9b3c8]">Academic scheduling platform</p>
            </div>
          </div>

          <div className="mb-7">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-indigo-400/25 bg-indigo-500/10 text-[#b8c0ff]">
              <LockKeyhole aria-hidden="true" className="h-4.5 w-4.5" />
            </div>
            <h1 className="mt-5 text-[28px] font-semibold tracking-[-0.03em] text-[#f4f6fc] leading-tight">
              Sign in to continue
            </h1>
            <p className="mt-1.5 text-[14px] leading-5 text-[#a9b3c8]">
              Sign in to your institution&apos;s workspace.
            </p>
          </div>

          <form className="space-y-4" onSubmit={handleSubmit}>
            {error && (
              <div
                ref={errorRef}
                tabIndex={-1}
                role="alert"
                className="flex gap-2.5 rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-[13px] text-rose-200 outline-none focus-visible:ring-2 focus-visible:ring-rose-400"
              >
                <AlertCircle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                <span>{error}</span>
              </div>
            )}

            <div className="space-y-1.5">
              <label htmlFor="auth-username" className="block text-[12px] font-medium text-[#d5dcf0]">
                Username or email
              </label>
              <div className="relative">
                <Mail
                  aria-hidden="true"
                  className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#7c88a8]"
                />
                <input
                  id="auth-username"
                  name="username"
                  type="text"
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  required
                  placeholder="Enter your email"
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  className="ts-auth-input h-11 w-full rounded-xl border border-white/[0.14] bg-[#13192a]/90 pl-10 pr-3.5 text-[13px] text-[#f4f6fc] placeholder:text-[#7f8ba8] outline-none transition-colors hover:border-indigo-300/35 focus:border-[#aeb7ff] focus:ring-2 focus:ring-indigo-400/25"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="auth-password" className="block text-[12px] font-medium text-[#d5dcf0]">
                Password
              </label>
              <div className="relative">
                <LockKeyhole
                  aria-hidden="true"
                  className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#7c88a8]"
                />
                <input
                  id="auth-password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  required
                  placeholder="Enter your password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  onKeyUp={(event) => setCapsLock(event.getModifierState('CapsLock'))}
                  onBlur={() => setCapsLock(false)}
                  className="ts-auth-input h-11 w-full rounded-xl border border-white/[0.14] bg-[#13192a]/90 pl-10 pr-10 text-[13px] text-[#f4f6fc] placeholder:text-[#7f8ba8] outline-none transition-colors hover:border-indigo-300/35 focus:border-[#aeb7ff] focus:ring-2 focus:ring-indigo-400/25"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-[#9aa5c2] transition-colors hover:bg-white/[0.08] hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#aeb7ff] cursor-pointer"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              {capsLock && (
                <p className="text-[11px] font-medium text-amber-300" role="status">
                  Caps Lock is on.
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={submitting || !username.trim() || !password}
              className="mt-3 inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-[#b8c0ff] px-4 text-[13px] font-semibold text-[#0b0f1b] transition-all hover:bg-[#c8ceff] active:scale-[0.99] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#aeb7ff] focus-visible:ring-offset-2 focus-visible:ring-offset-[#0b0f1b] disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
            >
              {submitting ? (
                <>
                  <LoaderCircle aria-hidden="true" className="h-4 w-4 animate-spin" />
                  Signing in…
                </>
              ) : (
                <>
                  Sign in
                  <ArrowRight aria-hidden="true" className="h-4 w-4" />
                </>
              )}
            </button>
          </form>

          <div className="mt-6 flex items-center justify-center gap-2 border-t border-white/[0.08] pt-5 text-[12px] text-[#9aa5c2]">
            <ShieldCheck aria-hidden="true" className="h-3.5 w-3.5 text-[#6edac1]" />
            <span>Your institution. Your workspace.</span>
          </div>

          <style>{`
            .ts-auth-input:-webkit-autofill,
            .ts-auth-input:-webkit-autofill:hover,
            .ts-auth-input:-webkit-autofill:focus {
              -webkit-text-fill-color: #f4f6fc;
              -webkit-box-shadow: 0 0 0px 1000px #13192a inset;
              transition: background-color 5000s ease-in-out 0s;
            }
          `}</style>
        </motion.section>
      </div>
    </main>
  );
}
