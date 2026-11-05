import { afterEach, describe, expect, it, vi } from 'vitest';
const { getMasterImpact } = vi.hoisted(() => ({ getMasterImpact: vi.fn() }));
vi.mock('@/lib/api', () => ({ timetableApi: { getMasterImpact } }));
import { confirmMasterDeletion } from '@/lib/master-delete-review';

describe('master deletion review', () => {
  afterEach(() => vi.restoreAllMocks());
  it('shows persisted dependency counts before confirming deletion', async () => {
    getMasterImpact.mockResolvedValue({ data: { references: [{ relationship: 'section_subjects.subject_id', count: 4 }], affected_versions: [{ id: 1 }] } });
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    expect(await confirmMasterDeletion('subjects', 7, 'course TEST')).toBe(false);
    expect(confirm).toHaveBeenCalledOnce();
    expect(confirm.mock.calls[0][0]).toContain('4 · section subjects.subject id');
    expect(confirm.mock.calls[0][0]).toContain('1 potentially affected');
  });
  it('does not ask for destructive confirmation when dependency lookup fails', async () => {
    getMasterImpact.mockRejectedValue(new Error('Dependency lookup failed'));
    const confirm = vi.spyOn(window, 'confirm');
    await expect(confirmMasterDeletion('sections', 8, 'section TEST')).rejects.toThrow('Dependency lookup failed');
    expect(confirm).not.toHaveBeenCalled();
  });
});
