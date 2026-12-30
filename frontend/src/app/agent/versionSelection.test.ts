import { describe, expect, it } from 'vitest';
import { selectAgentTimetableVersion } from './versionSelection';

describe('selectAgentTimetableVersion', () => {
  it('selects a saved tenant version when it is present', () => {
    const selected = selectAgentTimetableVersion([
      { id: 2, version_label: 'V2' },
      { id: 5, version_label: 'V5' },
    ], '5');

    expect(selected?.id).toBe(5);
  });

  it('returns null for a valid empty version list', () => {
    expect(selectAgentTimetableVersion([])).toBeNull();
  });

  it('rejects failed or malformed version responses instead of treating them as empty', () => {
    expect(() => selectAgentTimetableVersion(null)).toThrow(/unexpected format/i);
    expect(() => selectAgentTimetableVersion([{ version_label: 'V1' }])).toThrow(/invalid version/i);
  });
});
