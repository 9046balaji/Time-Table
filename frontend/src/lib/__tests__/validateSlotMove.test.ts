import { beforeEach, describe, expect, it, vi } from 'vitest';

const { postMock } = vi.hoisted(() => ({
  postMock: vi.fn(),
}));

vi.mock('axios', () => ({
  default: {
    create: vi.fn(() => ({
      get: vi.fn(),
      post: postMock,
      put: vi.fn(),
      patch: vi.fn(),
      delete: vi.fn(),
      interceptors: {
        request: { use: vi.fn() },
        response: { use: vi.fn() },
      },
    })),
  },
}));

import { timetableApi } from '../api';

describe('timetableApi.validateSlotMove payload contract', () => {
  beforeEach(() => {
    postMock.mockReset();
    postMock.mockResolvedValue({ data: { is_valid: true, conflicts: [] } });
  });

  it('posts exact DragDropSwapRequest payload to /api/v1/timetable/validate-move', async () => {
    const req = {
      entry_id: 12,
      version_id: 73,
      target_day: 'MON',
      target_period: 2,
    };

    const res = await timetableApi.validateSlotMove(req);

    expect(postMock).toHaveBeenCalledTimes(1);
    expect(postMock).toHaveBeenCalledWith('/api/v1/timetable/validate-move', req);
    expect(res.data.is_valid).toBe(true);
  });
});
