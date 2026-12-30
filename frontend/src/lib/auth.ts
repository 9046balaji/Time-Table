export const AUTH_TOKEN_KEY = 'token';
export const AUTH_STATE_EVENT = 'vfstr-auth-state-change';

let lastKnownToken: string | null = null;
const ME_CACHE_TTL_MS = 15_000;
let meCacheToken: string | null = null;
let meCacheAt = 0;
let meCacheResult: { ok: boolean; status: number; data: Record<string, unknown> | null } | null = null;
let meInflightToken: string | null = null;
let meInflightPromise: Promise<{ ok: boolean; status: number; data: Record<string, unknown> | null }> | null = null;

export function invalidateCurrentUserCache(): void {
  meCacheToken = null;
  meCacheAt = 0;
  meCacheResult = null;
  meInflightToken = null;
  meInflightPromise = null;
}

export function getAuthToken(): string | null {
  if (typeof window === 'undefined') return null;
  try {
    return window.localStorage.getItem(AUTH_TOKEN_KEY);
  } catch {
    return null;
  }
}

if (typeof window !== 'undefined') {
  lastKnownToken = getAuthToken();
  window.addEventListener('storage', (event: StorageEvent) => {
    if (event.key !== AUTH_TOKEN_KEY && event.key !== null) return;

    const nextToken = getAuthToken();
    const sessionChanged = nextToken !== lastKnownToken;
    lastKnownToken = nextToken;
    if (sessionChanged) {
      invalidateCurrentUserCache();
      // Propagate cross-tab sign-in, sign-out, and tenant-session changes to
      // the same consumers that handle an in-tab auth update.
      window.dispatchEvent(new CustomEvent(AUTH_STATE_EVENT, { detail: { sessionChanged: true } }));
    }
  });
}

export function setAuthToken(token: string): void {
  if (typeof window === 'undefined') return;
  const previousToken = getAuthToken();
  invalidateCurrentUserCache();
  window.localStorage.setItem(AUTH_TOKEN_KEY, token);
  lastKnownToken = token;
  window.dispatchEvent(new CustomEvent(AUTH_STATE_EVENT, {
    detail: { sessionChanged: previousToken !== token },
  }));
}

export function clearAuthToken(): void {
  if (typeof window === 'undefined') return;
  const previousToken = getAuthToken();
  invalidateCurrentUserCache();
  try {
    window.localStorage.removeItem(AUTH_TOKEN_KEY);
  } catch {
    // Keep the in-memory auth gate responsive when storage is unavailable.
  } finally {
    const nextToken = getAuthToken();
    lastKnownToken = nextToken;
    window.dispatchEvent(new CustomEvent(AUTH_STATE_EVENT, {
      detail: { sessionChanged: previousToken !== nextToken },
    }));
  }
}

export function signOut(): void {
  clearAuthToken();
}

function isTrustedApiRequest(input: RequestInfo | URL): boolean {
  if (typeof window === 'undefined') return false;
  const requestUrl = input instanceof Request ? input.url : String(input);
  const url = new URL(requestUrl, window.location.href);
  if (url.origin === window.location.origin) return true;

  const configuredApiUrl = process.env.NEXT_PUBLIC_API_URL;
  if (configuredApiUrl?.startsWith('http')) {
    try {
      if (url.origin === new URL(configuredApiUrl).origin) return true;
    } catch {
      // Invalid public configuration is ignored; never send a token to an unknown host.
    }
  }

  const localHosts = new Set(['localhost', '127.0.0.1', '[::1]']);
  return url.protocol === window.location.protocol
    && localHosts.has(url.hostname)
    && localHosts.has(window.location.hostname);
}

export async function authenticatedFetch(
  input: RequestInfo | URL,
  init: RequestInit = {},
): Promise<Response> {
  const token = getAuthToken();
  const headers = new Headers(input instanceof Request ? input.headers : undefined);
  new Headers(init.headers).forEach((value, key) => headers.set(key, value));
  if (token && isTrustedApiRequest(input)) headers.set('Authorization', `Bearer ${token}`);

  const response = await fetch(input, { ...init, headers });
  if (response.status === 401 && token) clearAuthToken();
  return response;
}

/**
 * Token-scoped, in-flight-deduplicated helper for GET /api/v1/auth/me.
 * Cleared immediately on token changes, sign-out, and 401 responses.
 */
export async function fetchCurrentUser(
  apiBaseUrl: string,
  options?: { bypassCache?: boolean },
): Promise<{ ok: boolean; status: number; data: Record<string, unknown> | null }> {
  const token = getAuthToken();
  if (!token) return { ok: false, status: 401, data: null };

  const now = Date.now();
  if (
    !options?.bypassCache &&
    meCacheResult &&
    meCacheToken === token &&
    now - meCacheAt < ME_CACHE_TTL_MS
  ) {
    return meCacheResult;
  }

  if (!options?.bypassCache && meInflightPromise && meInflightToken === token) {
    return meInflightPromise;
  }

  const reqToken = token;
  const promise = authenticatedFetch(`${apiBaseUrl}/api/v1/auth/me`, { cache: 'no-store' })
    .then(async (response) => {
      let data: Record<string, unknown> | null = null;
      if (response.ok) {
        try {
          const parsed: unknown = await response.json();
          if (parsed && typeof parsed === 'object') data = parsed as Record<string, unknown>;
        } catch {
          data = null;
        }
      }
      const result = { ok: response.ok, status: response.status, data };
      if (getAuthToken() === reqToken && response.ok) {
        meCacheToken = reqToken;
        meCacheAt = Date.now();
        meCacheResult = result;
      }
      return result;
    })
    .finally(() => {
      if (meInflightPromise === promise) {
        meInflightPromise = null;
        meInflightToken = null;
      }
    });

  meInflightToken = reqToken;
  meInflightPromise = promise;
  return promise;
}
