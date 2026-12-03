import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { importExcel, reportProbe, fidelityProbe } = vi.hoisted(() => ({
  importExcel: vi.fn(),
  reportProbe: vi.fn(() => null),
  fidelityProbe: vi.fn(() => null),
}));

vi.mock('@/lib/api', () => ({ timetableApi: { importExcel } }));
vi.mock('@/components/clash/ClashInspector', () => ({ ClashInspector: reportProbe }));
vi.mock('@/components/import/ImportFidelityNotice', () => ({ ImportFidelityNotice: fidelityProbe }));

import ImportPage from '../page';

describe('ImportPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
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
    expect(screen.getByText(/does not create or import institution data/i)).toBeInTheDocument();
    expect(screen.queryByText(/College B/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /commit/i })).not.toBeInTheDocument();
  });
});
