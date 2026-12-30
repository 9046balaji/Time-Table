import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { importExcel, commitGenericWorkbookEvidence, getLatestGenericWorkbookEvidence, reportProbe, fidelityProbe, userRole } = vi.hoisted(() => ({
  importExcel: vi.fn(),
  commitGenericWorkbookEvidence: vi.fn(),
  getLatestGenericWorkbookEvidence: vi.fn(),
  reportProbe: vi.fn(() => null),
  fidelityProbe: vi.fn(() => null),
  userRole: { value: 'STUDENT' as string },
}));

vi.mock('@/lib/api', () => ({
  getApiBaseUrl: () => '',
  timetableApi: { importExcel, commitGenericWorkbookEvidence, getLatestGenericWorkbookEvidence },
}));
vi.mock('@/lib/auth', () => ({
  AUTH_STATE_EVENT: 'test-auth-state-change',
  fetchCurrentUser: vi.fn(async () => ({
    ok: true,
    data: { role: userRole.value },
  })),
}));
vi.mock('@/components/clash/ClashInspector', () => ({ ClashInspector: reportProbe }));
vi.mock('@/components/import/ImportFidelityNotice', () => ({ ImportFidelityNotice: fidelityProbe }));

import ImportPage from '../page';

describe('ImportPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    userRole.value = 'STUDENT';
    getLatestGenericWorkbookEvidence.mockResolvedValue({ data: null });
  });

  it('clears the previous workbook report when a new upload fails', async () => {
    importExcel.mockResolvedValueOnce({ data: { filename: 'first.xlsx' } });
    importExcel.mockRejectedValueOnce({ response: { data: { detail: 'The second workbook could not be parsed.' } } });
    render(<ImportPage />);

    const input = screen.getByLabelText('Upload Excel Timetable File');
    fireEvent.change(input, { target: { files: [new File(['first'], 'first.xlsx')] } });
    await waitFor(() => expect(reportProbe).toHaveBeenCalled());
    expect(reportProbe.mock.calls.at(-1)?.[0]).toMatchObject({ filename: 'first.xlsx' });

    reportProbe.mockClear();
    fireEvent.change(input, { target: { files: [new File(['second'], 'second.xlsx')] } });

    expect(await screen.findByRole('alert')).toHaveTextContent('The second workbook could not be parsed.');
    expect(reportProbe).not.toHaveBeenCalled();
  });

  it('rejects legacy .xls selections without calling the API or retaining an old report', async () => {
    importExcel.mockResolvedValueOnce({ data: { filename: 'first.xlsx' } });
    render(<ImportPage />);

    const input = screen.getByLabelText('Upload Excel Timetable File');
    fireEvent.change(input, { target: { files: [new File(['first'], 'first.xlsx')] } });
    await waitFor(() => expect(reportProbe).toHaveBeenCalled());
    expect(importExcel).toHaveBeenCalledTimes(1);

    reportProbe.mockClear();
    fireEvent.change(input, { target: { files: [new File(['legacy'], 'legacy.xls')] } });

    expect(screen.getByRole('alert')).toHaveTextContent('Please upload an .xlsx workbook. Legacy .xls files are not supported.');
    expect(importExcel).toHaveBeenCalledTimes(1);
    expect(reportProbe).not.toHaveBeenCalled();
  });

  it('shows only a generic unsaved preview and does not expose College B data on the active institution page', async () => {
    importExcel.mockResolvedValueOnce({ data: { filename: 'source.xlsx' } });
    render(<ImportPage />);

    expect(screen.queryByText(/College B/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/2026–27/i)).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Upload Excel Timetable File'), {
      target: { files: [new File(['source'], 'source.xlsx')] },
    });

    expect(await screen.findByText('Preview only — not saved to the database')).toBeInTheDocument();
    expect(screen.getByText(/pending evidence preserves the worksheet rows for review/i)).toBeInTheDocument();
    expect(screen.queryByText(/College B/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /commit/i })).not.toBeInTheDocument();
  });

  it('lets institution admins store all raw worksheet rows as pending evidence and shows the readback', async () => {
    userRole.value = 'ADMIN';
    const file = new File(['source'], 'institution.xlsx');
    const saved = {
      batch_id: 41,
      status: 'RECONCILED',
      institution_id: 8,
      source_fingerprint: 'f'.repeat(64),
      source_filename: 'institution.xlsx',
      source_kind: 'GENERIC_WORKBOOK_PENDING_EVIDENCE',
      proposal_state: 'PENDING_REVIEW',
      operational_configuration_applied: false,
      readback_complete: true,
      field_diff_total: 0,
      idempotent: false,
      proposed_column_mapping: { section_name: 'Section', subject_code: 'Code' },
      counts: { Sections: { source: 3, parsed: 3, persisted: 3, readback: 3, missing: 0, extra: 0, field_diff_count: 0 } },
      total_source_rows: 3,
      total_readback_rows: 3,
      diagnostics: [],
    };
    importExcel.mockResolvedValueOnce({ data: { filename: 'institution.xlsx', source_fingerprint: 'f'.repeat(64) } });
    commitGenericWorkbookEvidence.mockResolvedValueOnce({ data: saved });
    render(<ImportPage />);

    fireEvent.change(screen.getByLabelText('Upload Excel Timetable File'), { target: { files: [file] } });
    fireEvent.click(await screen.findByRole('button', { name: 'Store worksheet rows for review' }));

    await waitFor(() => expect(commitGenericWorkbookEvidence).toHaveBeenCalledWith(
      file,
      'f'.repeat(64),
      { section_name: 'Section', subject_code: 'Course Code' },
    ));
    expect(await screen.findByText('Source workbook stored as pending evidence')).toBeInTheDocument();
    expect(screen.getByText(/3 rows read back across 1 worksheets/)).toBeInTheDocument();
    expect(screen.getByText(/Operational timetable configuration was not applied/)).toBeInTheDocument();
  });

  it('clears a parsed workbook preview when the authenticated institution changes', async () => {
    userRole.value = 'ADMIN';
    importExcel.mockResolvedValueOnce({ data: { filename: 'institution.xlsx', source_fingerprint: 'a'.repeat(64) } });
    render(<ImportPage />);

    fireEvent.change(screen.getByLabelText('Upload Excel Timetable File'), {
      target: { files: [new File(['source'], 'institution.xlsx')] },
    });
    expect(await screen.findByText('Preview only — not saved to the database')).toBeInTheDocument();

    window.dispatchEvent(new Event('test-auth-state-change'));

    await waitFor(() => expect(screen.queryByText('Preview only — not saved to the database')).not.toBeInTheDocument());
  });

  it('does not restore an old-tenant workbook preview when an upload finishes after an auth change', async () => {
    userRole.value = 'ADMIN';
    let resolveUpload: ((value: { data: { filename: string; source_fingerprint: string } }) => void) | undefined;
    importExcel.mockReturnValueOnce(new Promise((resolve) => { resolveUpload = resolve; }));
    render(<ImportPage />);

    fireEvent.change(screen.getByLabelText('Upload Excel Timetable File'), {
      target: { files: [new File(['source'], 'institution.xlsx')] },
    });
    window.dispatchEvent(new Event('test-auth-state-change'));
    resolveUpload?.({ data: { filename: 'institution.xlsx', source_fingerprint: 'b'.repeat(64) } });

    await waitFor(() => expect(screen.queryByText('Preview only — not saved to the database')).not.toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /store worksheet rows/i })).not.toBeInTheDocument();
  });
});
