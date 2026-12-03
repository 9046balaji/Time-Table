import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { getMock } = vi.hoisted(() => ({ getMock: vi.fn() }));

vi.mock('axios', () => {
  const instance = {
    get: getMock,
    interceptors: {
      request: { use: vi.fn() },
      response: { use: vi.fn() },
    },
  };
  return {
    default: {
      create: vi.fn(() => instance),
      isAxiosError: vi.fn(() => false),
    },
  };
});

import { timetableApi } from '../api';
import { institutionsApi } from '../institutionsApi';
import { clearAuthToken, setAuthToken } from '../auth';

describe('configuration GET cache session scope', () => {
  beforeEach(() => {
    getMock.mockReset();
    getMock.mockImplementation(async (url: string) => ({ data: [{ url }] }));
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

  it('sends explicit institution-wide calendar scope for blank-year readiness', async () => {
    await institutionsApi.getReadiness(42, undefined, undefined, true, true);

    expect(getMock).toHaveBeenLastCalledWith(
      '/api/v1/institutions/42/readiness',
      { params: { aggregate_active_shifts: true, institution_wide_calendar: true } },
    );
  });
});
