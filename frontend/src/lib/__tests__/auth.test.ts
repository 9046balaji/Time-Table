import { afterEach, describe, expect, it, vi } from 'vitest';
import { authenticatedFetch, clearAuthToken, getAuthToken, setAuthToken } from '../auth';

describe('authenticatedFetch', () => {
  afterEach(() => {
    clearAuthToken();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('attaches the saved bearer token to same-origin API requests', async () => {
    setAuthToken('test-session-token');
    const fetchMock = vi.fn(async () => ({ status: 200 }) as Response);
    vi.stubGlobal('fetch', fetchMock);

    await authenticatedFetch('/api/v1/sections');

    const init = fetchMock.mock.calls[0]?.[1];
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer test-session-token');
  });

  it('does not send the bearer token to an untrusted origin', async () => {
    setAuthToken('test-session-token');
    const fetchMock = vi.fn(async () => ({ status: 200 }) as Response);
    vi.stubGlobal('fetch', fetchMock);

    await authenticatedFetch('https://third-party.example/data');

    const init = fetchMock.mock.calls[0]?.[1];
    expect(new Headers(init?.headers).has('Authorization')).toBe(false);
  });

  it('clears an expired token when the API returns 401', async () => {
    setAuthToken('expired-session-token');
    vi.stubGlobal('fetch', vi.fn(async () => ({ status: 401 }) as Response));

    await authenticatedFetch('/api/v1/timetable/versions');

    expect(getAuthToken()).toBeNull();
  });
});
