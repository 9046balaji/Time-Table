'use client';

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { AlertCircle, ArrowRight, LoaderCircle, LockKeyhole } from 'lucide-react';
import { authenticatedFetch, clearAuthToken, getAuthToken, setAuthToken, AUTH_STATE_EVENT } from '@/lib/auth';
import { getApiBaseUrl } from '@/lib/api';

type GateState = 'checking' | 'signed-out' | 'signed-in';
type LoginResponse = { access_token: string };

const QUICK_SIGN_IN = {
  collegeA: { username: 'demo@local.test', password: 'Demo123!' },
  collegeB: {
    username: 'collegeb.admin.b97d07a56f@demo.local',
    password: 'A7htl6VU45xFhHnij6Ccca8Dp5N9OPKl',
  },
} as const;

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
  const [gateState, setGateState] = useState<GateState>('checking');
  const [username, setUsername] = useState(process.env.NEXT_PUBLIC_DEMO_USERNAME || '');
  const [password, setPassword] = useState(process.env.NEXT_PUBLIC_DEMO_PASSWORD || '');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const errorRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    const handleAuthStateChange = () => {
      if (!getAuthToken()) setGateState('signed-out');
    };
    const handleStorage = (event: StorageEvent) => {
      if (event.key === 'token' && !event.newValue) setGateState('signed-out');
    };

    window.addEventListener(AUTH_STATE_EVENT, handleAuthStateChange);
    window.addEventListener('storage', handleStorage);

    if (!getAuthToken()) {
      setGateState('signed-out');
    } else {
      authenticatedFetch(`${getApiBaseUrl()}/api/v1/auth/me`, { cache: 'no-store' })
        .then((response) => {
          if (active) setGateState(response.ok ? 'signed-in' : 'signed-out');
        })
        .catch(() => {
          if (active) setGateState('signed-out');
        });
    }

    return () => {
      active = false;
      window.removeEventListener(AUTH_STATE_EVENT, handleAuthStateChange);
      window.removeEventListener('storage', handleStorage);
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
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 text-slate-700 dark:bg-slate-950 dark:text-slate-200">
        <div role="status" className="flex items-center gap-3 text-sm font-medium">
          <LoaderCircle aria-hidden="true" className="h-5 w-5 animate-spin text-blue-600" />
          Verifying your session…
        </div>
      </div>
    );
  }

  if (gateState === 'signed-in') return <>{children}</>;

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-10 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <section className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900 sm:p-8">
        <div className="mb-7 flex items-center gap-3">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300">
            <LockKeyhole aria-hidden="true" className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-bold uppercase tracking-wide text-blue-700 dark:text-blue-300">VFSTR · ACSE</p>
            <p className="mt-0.5 text-sm text-slate-600 dark:text-slate-400">Timetable Management</p>
          </div>
        </div>

        <h1 className="text-2xl font-extrabold tracking-tight">Sign in to continue</h1>
        <p className="mt-2 text-sm leading-6 text-slate-600 dark:text-slate-400">
          Sign in with your department account to load timetable and configuration data.
        </p>

        <form className="mt-7 space-y-5" onSubmit={handleSubmit}>
          <div className="space-y-3 rounded-xl border border-blue-100 bg-blue-50/80 p-3 text-xs text-blue-900 dark:border-blue-900/50 dark:bg-blue-950/30 dark:text-blue-200">
            <p className="font-semibold text-blue-950 dark:text-blue-100">Quick Sign-in</p>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                aria-label="Fill College A demo login"
                onClick={() => {
                  setUsername(QUICK_SIGN_IN.collegeA.username);
                  setPassword(QUICK_SIGN_IN.collegeA.password);
                }}
                className="min-h-11 rounded-lg bg-blue-600 px-3 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-blue-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-2 dark:bg-blue-500 dark:hover:bg-blue-400"
              >
                College A demo
              </button>
              <button
                type="button"
                aria-label="Fill College B admin login"
                onClick={() => {
                  setUsername(QUICK_SIGN_IN.collegeB.username);
                  setPassword(QUICK_SIGN_IN.collegeB.password);
                }}
                className="min-h-11 rounded-lg bg-blue-600 px-3 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-blue-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-2 dark:bg-blue-500 dark:hover:bg-blue-400"
              >
                College B admin
              </button>
            </div>
            <div className="space-y-1 break-all text-[11px] leading-4">
              <p><span className="font-semibold">College A:</span> {QUICK_SIGN_IN.collegeA.username} · {QUICK_SIGN_IN.collegeA.password}</p>
              <p><span className="font-semibold">College B:</span> {QUICK_SIGN_IN.collegeB.username} · {QUICK_SIGN_IN.collegeB.password}</p>
            </div>
          </div>

          {error && (
            <div
              ref={errorRef}
              tabIndex={-1}
              role="alert"
              className="flex gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800 outline-none focus-visible:ring-2 focus-visible:ring-rose-500 dark:border-rose-900/70 dark:bg-rose-950/40 dark:text-rose-200"
            >
              <AlertCircle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <div className="space-y-1.5">
            <label htmlFor="auth-username" className="text-sm font-semibold">Username or email</label>
            <input
              id="auth-username"
              name="username"
              type="text"
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              required
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              className="h-11 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-600/20 dark:border-slate-700 dark:bg-slate-950 dark:focus:border-blue-400 dark:focus:ring-blue-400/20"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="auth-password" className="text-sm font-semibold">Password</label>
            <input
              id="auth-password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="h-11 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-600/20 dark:border-slate-700 dark:bg-slate-950 dark:focus:border-blue-400 dark:focus:ring-blue-400/20"
            />
          </div>

          <button
            type="submit"
            disabled={submitting || !username.trim() || !password}
            className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-blue-700 px-4 text-sm font-bold text-white transition hover:bg-blue-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60 dark:bg-blue-600 dark:hover:bg-blue-500 dark:focus-visible:ring-offset-slate-900"
          >
            {submitting ? (
              <><LoaderCircle aria-hidden="true" className="h-4 w-4 animate-spin" /> Signing in…</>
            ) : (
              <>Sign in <ArrowRight aria-hidden="true" className="h-4 w-4" /></>
            )}
          </button>
        </form>
      </section>
    </main>
  );
}
