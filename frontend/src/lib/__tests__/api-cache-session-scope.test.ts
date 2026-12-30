import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { getMock, postMock } = vi.hoisted(() => ({
  getMock: vi.fn(),
  postMock: vi.fn(),
}));

vi.mock('axios', () => {
  const requestHandlers: Array<(config: Record<string, any>) => Record<string, any>> = [];
  const responseHandlers: Array<{
    onFulfilled?: (res: any) => any;
    onRejected?: (err: any) => any;
  }> = [];

  const runWithInterceptors = async (
    rawConfig: Record<string, any>,
    execute: () => Promise<any>,
  ) => {
    let config: Record<string, any> = { headers: {}, ...rawConfig };
    for (const handler of requestHandlers) {
      config = handler(config);
    }
    try {
      let response = await execute();
      response = { ...response, config };
      for (const handler of responseHandlers) {
        if (handler.onFulfilled) {
          response = await handler.onFulfilled(response);
        }
      }
      return response;
    } catch (error) {
      let err = error;
      if (err && typeof err === 'object') {
        (err as Record<string, any>).config = config;
      }
      for (const handler of responseHandlers) {
        if (handler.onRejected) {
          err = await handler.onRejected(err);
        }
      }
      throw err;
    }
  };

  const instance = {
    get: (url: string, config?: Record<string, any>) =>
      runWithInterceptors({ url, method: 'get', ...config }, () =>
        config !== undefined ? getMock(url, config) : getMock(url),
      ),
    post: (url: string, data?: unknown, config?: Record<string, any>) =>
      runWithInterceptors({ url, method: 'post', data, ...config }, () =>
        config !== undefined ? postMock(url, data, config) : postMock(url, data),
      ),
    interceptors: {
      request: {
        use: vi.fn((onFulfilled: (config: Record<string, any>) => Record<string, any>) => {
          requestHandlers.push(onFulfilled);
          return requestHandlers.length - 1;
        }),
      },
      response: {
        use: vi.fn((onFulfilled?: (res: any) => any, onRejected?: (err: any) => any) => {
          responseHandlers.push({ onFulfilled, onRejected });
          return responseHandlers.length - 1;
        }),
      },
    },
  };
  return {
    default: {
      create: vi.fn(() => instance),
      isAxiosError: vi.fn(() => false),
    },
  };
});

import { academicPolicyApi, timetableApi } from '../api';
import { institutionsApi } from '../institutionsApi';
import { clearAuthToken, setAuthToken } from '../auth';

describe('configuration GET cache session scope', () => {
  beforeEach(() => {
    getMock.mockReset();
    postMock.mockReset();
    getMock.mockImplementation(async (url: string) => ({ data: [{ url }] }));
    postMock.mockImplementation(async (url: string) => ({ data: { url } }));
    setAuthToken('institution-a-session');
  });

  afterEach(() => {
    clearAuthToken();
  });

  it('does not reuse a cached configuration response after tenant session switching', async () => {
    await timetableApi.getCalendarShifts(42);
    await timetableApi.getCalendarShifts(42);
    expect(getMock).toHaveBeenCalledTimes(1);

    setAuthToken('institution-b-session');
    await timetableApi.getCalendarShifts(42);

    expect(getMock).toHaveBeenCalledTimes(2);
  });

  it('invalidates cached tenant data after a token replacement in another tab', async () => {
    await timetableApi.getCalendarShifts(42);
    await timetableApi.getCalendarShifts(42);
    expect(getMock).toHaveBeenCalledTimes(1);

    window.localStorage.setItem('token', 'institution-b-session');
    window.dispatchEvent(new StorageEvent('storage', {
      key: 'token',
      oldValue: 'institution-a-session',
      newValue: 'institution-b-session',
      storageArea: window.localStorage,
    }));

    await timetableApi.getCalendarShifts(42);
    expect(getMock).toHaveBeenCalledTimes(2);
  });

  it('does not return an old-tenant response when its request finishes after a session switch', async () => {
    let resolveOldRequest: ((value: { data: unknown }) => void) | undefined;
    getMock.mockImplementationOnce(() => new Promise((resolve) => {
      resolveOldRequest = resolve;
    }));

    const oldTenantRequest = timetableApi.getCalendarShifts(42);
    setAuthToken('institution-b-session');
    resolveOldRequest?.({ data: [{ id: 'old-tenant-calendar' }] });

    await expect(oldTenantRequest).rejects.toMatchObject({ name: 'StaleAuthSessionResponseError' });
  });

  it('sends explicit institution-wide calendar scope for blank-year readiness', async () => {
    await institutionsApi.getReadiness(42, undefined, undefined, true, true);

    expect(getMock).toHaveBeenLastCalledWith(
      '/api/v1/institutions/42/readiness',
      { params: { aggregate_active_shifts: true, institution_wide_calendar: true } },
    );
  });

  it('rejects direct api.get calls when auth session changes while request is in flight', async () => {
    let resolveOldGet: ((value: { data: unknown }) => void) | undefined;
    getMock.mockImplementationOnce(() => new Promise((resolve) => {
      resolveOldGet = resolve;
    }));

    const pendingDirectGet = academicPolicyApi.topics();
    setAuthToken('institution-b-session');
    resolveOldGet?.({ data: { topics: [] } });

    await expect(pendingDirectGet).rejects.toMatchObject({ name: 'StaleAuthSessionResponseError' });
  });

  it('rejects direct api.post calls when auth session changes while request is in flight', async () => {
    let resolveOldPost: ((value: { data: unknown }) => void) | undefined;
    postMock.mockImplementationOnce(() => new Promise((resolve) => {
      resolveOldPost = resolve;
    }));

    const pendingDirectPost = timetableApi.createSection({ name: 'CSE-A', strength: 60 });
    setAuthToken('institution-b-session');
    resolveOldPost?.({ data: { id: 1, name: 'CSE-A', strength: 60 } });

    await expect(pendingDirectPost).rejects.toMatchObject({ name: 'StaleAuthSessionResponseError' });
  });
});
