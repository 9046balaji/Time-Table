import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import ImportPage from './page';
import { timetableApi } from '@/lib/api';

vi.mock('@/lib/api', () => ({
  getApiBaseUrl: () => '',
  timetableApi: {
    previewCSE4ApprovalMappings: vi.fn(),
    commitCSE4ApprovalMappings: vi.fn(),
    getLatestCSE4ApprovalMappingsBatch: vi.fn(),
    getLatestGenericWorkbookEvidence: vi.fn(),
    importExcel: vi.fn(),
  },
}));

vi.mock('@/lib/auth', () => ({
  AUTH_STATE_EVENT: 'test-auth-state-change',
  fetchCurrentUser: async (...args: Parameters<typeof fetch>) => { const response = await fetch(...args); return { ok: response.ok, data: await response.json() }; },
}));

vi.mock('@/components/clash/ClashInspector', () => ({ ClashInspector: () => null }));
vi.mock('@/components/import/ApprovalMappingReviewWorkspace', () => ({ ApprovalMappingReviewWorkspace: () => null }));
vi.mock('@/components/import/ImportFidelityNotice', () => ({ ImportFidelityNotice: () => null }));
vi.mock('@/components/import/ImportCalendarWarningNotice', () => ({ ImportCalendarWarningNotice: () => null }));
vi.mock('@/components/import/UniversalColumnMapper', () => ({ UniversalColumnMapper: () => null }));

describe('ImportPage CSE4 approval-mappings staging', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(timetableApi.getLatestCSE4ApprovalMappingsBatch).mockResolvedValue({ data: null } as never);
    vi.mocked(timetableApi.getLatestGenericWorkbookEvidence).mockResolvedValue({ data: null } as never);
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ role: 'SUPER_ADMIN' }),
    } as Response));
  });
  afterEach(() => vi.unstubAllGlobals());

  it('previews and stores mapping rows while clearly keeping them pending', async () => {
    vi.mocked(timetableApi.previewCSE4ApprovalMappings).mockResolvedValue({
      data: {
        filename: 'CSE4_Source_Based_Approval_Mappings.xlsx',
        source_fingerprint: 'a'.repeat(64),
        source_counts: { 'Room Assignments': 446, Calendar: 9 },
        total_source_records: 1423,
        write_performed: false,
        proposal_summary: {
          proposal_state: 'PENDING_APPROVAL',
          operational_configuration_applied: false,
          room_proposals: 423,
          additional_room_proposals: 13,
          room_proposals_unresolved: 23,
          approved_room_values: 0,
          approved_room_type_values: 0,
          approved_floor_values: 0,
          approved_physical_room_ids: 0,
          approved_faculty_values: 0,
          approved_identity_values: 0,
          approved_joint_event_values: 0,
          pending_demand_and_joint_event_rows: 381,
          known_room_collision: {
            occurrence: 'sec14!H5',
            proposed_room: null,
            options_without_known_overlap: null,
            overlap_evidence: 'N-506: 1',
          },
        },
      },
    } as never);
    vi.mocked(timetableApi.commitCSE4ApprovalMappings).mockResolvedValue({
      data: {
        batch_id: 12,
        status: 'RECONCILED',
        institution_id: 2,
        academic_year_id: 3,
        source_fingerprint: 'a'.repeat(64),
        source_kind: 'CSE4_SOURCE_BASED_APPROVAL_MAPPINGS',
        proposal_state: 'PENDING_APPROVAL',
        operational_configuration_applied: false,
        idempotent: false,
        counts: { 'Room Assignments': { source: 446, parsed: 446, persisted: 446, readback: 446, missing: 0, extra: 0, field_diff_count: 0 } },
        draft: {},
      },
    } as never);

    render(<ImportPage />);
    await screen.findByRole('heading', { name: 'CSE4 source-based approval mappings' });
    const file = new File(['source'], 'CSE4_Source_Based_Approval_Mappings.xlsx', {
      type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    });
    fireEvent.change(screen.getByLabelText('Upload CSE4 source-based approval mappings workbook'), {
      target: { files: [file] },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Preview mappings' }));

    await waitFor(() => expect(timetableApi.previewCSE4ApprovalMappings).toHaveBeenCalledWith(file));
    expect(await screen.findByText(/423 of 446 activities have proposed rooms/)).toBeInTheDocument();
    expect(screen.getByText(/sec14!H5 has N-506: 1/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Store pending evidence' }));
    await waitFor(() => expect(timetableApi.commitCSE4ApprovalMappings).toHaveBeenCalledWith(file, 'a'.repeat(64)));
    expect(await screen.findByText(/Source rows saved and reconciled as pending evidence/)).toBeInTheDocument();
    expect(screen.getByText(/No operational timetable configuration was applied/)).toBeInTheDocument();
  });

  it('does not show super-admin staging controls to other roles', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ role: 'ADMIN' }),
    } as Response));

    render(<ImportPage />);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.queryByRole('heading', { name: 'CSE4 source-based approval mappings' })).toBeNull();
  });
});
