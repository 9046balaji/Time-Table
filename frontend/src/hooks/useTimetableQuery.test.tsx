import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { validateSlotMove } = vi.hoisted(() => ({
  validateSlotMove: vi.fn(),
}));

vi.mock('@/lib/api', () => ({
  timetableApi: {
    getTimetable: vi.fn(),
    getSections: vi.fn(),
    validateSlotMove,
  },
}));

vi.mock('@/hooks/useToast', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

import { useTimetableQuery } from './useTimetableQuery';

describe('useTimetableQuery', () => {
  beforeEach(() => {
    validateSlotMove.mockResolvedValue({ data: { is_valid: true } });
  });

  it('validates a slot move against the selected timetable version', async () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    const wrapper = ({ children }: { children: React.ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useTimetableQuery('II AIML-A', 73), { wrapper });

    act(() => {
      result.current.swapSlot({ entryId: '12', targetDay: 'MON', targetPeriod: 2 });
    });

    await waitFor(() => {
      expect(validateSlotMove).toHaveBeenCalledWith({
        entry_id: 12,
        version_id: 73,
        target_day: 'MON',
        target_period: 2,
      });
    });

    client.clear();
  });
});
