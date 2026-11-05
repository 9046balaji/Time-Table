import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { previewCSV, importCSVData, downloadCSVTemplate, exportMasterData } = vi.hoisted(() => ({
  previewCSV: vi.fn(), importCSVData: vi.fn(), downloadCSVTemplate: vi.fn(), exportMasterData: vi.fn(),
}));

vi.mock('@/lib/api', () => ({ timetableApi: { previewCSV, importCSVData, downloadCSVTemplate, exportMasterData } }));

import { BulkMasterDataTools } from '../BulkMasterDataTools';

describe('BulkMasterDataTools', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    previewCSV.mockResolvedValue({ data: { entity_type: 'faculty', valid_count: 1, total_rows: 1, accepted_rows: [2], errors: [], can_commit: true } });
    importCSVData.mockResolvedValue({ data: { success: true, imported_count: 1, valid_count: 1, total_rows: 1, errors: [], message: 'Successfully imported 1 faculty record.' } });
  });

  it('requires a clean preview before committing the all-or-nothing import', async () => {
    render(<BulkMasterDataTools />);
    const file = new File(['name,employee_id\nAda Lovelace,VF-1'], 'faculty.csv', { type: 'text/csv' });
    fireEvent.change(screen.getByLabelText('Choose CSV file'), { target: { files: [file] } });

    fireEvent.click(screen.getByRole('button', { name: 'Preview import' }));
    expect(await screen.findByText(/1 of 1 rows valid/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Commit validated import' }));

    await waitFor(() => expect(importCSVData).toHaveBeenCalledWith('faculty', file));
    expect(await screen.findByText('Successfully imported 1 faculty record.')).toHaveAttribute('role', 'status');
  });

  it('does not enable commit when preview reports invalid rows', async () => {
    previewCSV.mockResolvedValue({ data: { entity_type: 'faculty', valid_count: 1, total_rows: 2, accepted_rows: [2], errors: ['Row 3: duplicate employee ID'], can_commit: false } });
    render(<BulkMasterDataTools />);
    const file = new File(['bad rows'], 'faculty.csv', { type: 'text/csv' });
    fireEvent.change(screen.getByLabelText('Choose CSV file'), { target: { files: [file] } });
    fireEvent.click(screen.getByRole('button', { name: 'Preview import' }));

    expect(await screen.findByText('Row 3: duplicate employee ID')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Commit validated import' })).toBeDisabled();
    expect(importCSVData).not.toHaveBeenCalled();
  });
});
