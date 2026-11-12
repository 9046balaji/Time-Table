export const AUTH_TOKEN_KEY = 'token';
export const AUTH_STATE_EVENT = 'vfstr-auth-state-change';

export function getAuthToken(): string | null {
  if (typeof window === 'undefined') return null;
  try {
    return window.localStorage.getItem(AUTH_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token: string): void {
  if (typeof window === 'undefined') return;
  window.localStorage.setItem(AUTH_TOKEN_KEY, token);
  window.dispatchEvent(new Event(AUTH_STATE_EVENT));
}

export function clearAuthToken(): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.removeItem(AUTH_TOKEN_KEY);
  } catch {
    // Keep the in-memory auth gate responsive when storage is unavailable.
  } finally {
    window.dispatchEvent(new Event(AUTH_STATE_EVENT));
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
