import { describe, expect, it } from 'vitest';
import { referenceRecords } from './referenceRecords';

describe('referenceRecords', () => {
  it('accepts array and paginated items responses', () => {
    expect(referenceRecords([{ id: 1 }], 'Faculty')).toEqual([{ id: 1 }]);
    expect(referenceRecords({ items: [{ id: 2 }] }, 'Rooms')).toEqual([{ id: 2 }]);
  });

  it('rejects malformed payloads instead of returning an empty list', () => {
    expect(() => referenceRecords({ rows: [] }, 'Subjects')).toThrow(/unexpected response format/i);
    expect(() => referenceRecords({ items: null }, 'Subjects')).toThrow(/unexpected response format/i);
  });
});
