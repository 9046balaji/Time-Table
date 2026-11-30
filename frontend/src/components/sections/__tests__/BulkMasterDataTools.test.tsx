import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { previewCSV, importCSVData, downloadCSVTemplate, exportMasterData, getRooms, getMasterImpact, bulkMasterState } = vi.hoisted(() => ({
  previewCSV: vi.fn(), importCSVData: vi.fn(), downloadCSVTemplate: vi.fn(), exportMasterData: vi.fn(),
  getRooms: vi.fn(), getMasterImpact: vi.fn(), bulkMasterState: vi.fn(),
}));

vi.mock('@/lib/api', () => ({ timetableApi: { previewCSV, importCSVData, downloadCSVTemplate, exportMasterData, getRooms, getMasterImpact, bulkMasterState } }));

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
    fireEvent.click(screen.getByRole('button', { name: /Import \d+ records?/ }));

    await waitFor(() => expect(importCSVData).toHaveBeenCalledWith('faculty', file));
    expect(await screen.findByRole('status')).toHaveTextContent('Successfully imported 1 faculty record.');
  });

  it('does not enable commit when preview reports invalid rows', async () => {
    previewCSV.mockResolvedValue({ data: { entity_type: 'faculty', valid_count: 1, total_rows: 2, accepted_rows: [2], errors: ['Row 3: duplicate employee ID'], can_commit: false } });
    render(<BulkMasterDataTools />);
    const file = new File(['bad rows'], 'faculty.csv', { type: 'text/csv' });
    fireEvent.change(screen.getByLabelText('Choose CSV file'), { target: { files: [file] } });
    fireEvent.click(screen.getByRole('button', { name: 'Preview import' }));

    expect(await screen.findByText('Row 3: duplicate employee ID')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Import \d+ records?/ })).toBeDisabled();
    expect(importCSVData).not.toHaveBeenCalled();
  });

  it('preserves guarded undo when switching between data-tool tasks', async () => {
    const revision = '2026-11-05T09:00:00Z';
    getRooms.mockResolvedValue({ data: [{ id: 1, code: 'R101', is_available: false, updated_at: revision }] });
    getMasterImpact.mockResolvedValue({ data: { affected_versions: [] } });
    const undoChanges = [{ id: 1, value: true, expected_updated_at: revision }];
    bulkMasterState.mockResolvedValue({ data: { changed_count: 1, entity_type: 'rooms', undo_changes: undoChanges } });
    render(<BulkMasterDataTools />);
    expect(getRooms).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Bulk changes', exact: true }));
    const record = await screen.findByRole('checkbox', { name: /R101/ });
    fireEvent.click(record);
    const state = screen.getByLabelText('New state');
    expect(state).toHaveValue('');
    expect(screen.getByRole('button', { name: 'Review 1 selected records' })).toBeDisabled();
    fireEvent.change(state, { target: { value: 'true' } });
    fireEvent.change(screen.getByLabelText('Reason for change'), { target: { value: 'Scheduled maintenance' } });
    fireEvent.click(screen.getByRole('button', { name: 'Review 1 selected records' }));
    const apply = screen.getByRole('button', { name: 'Apply reviewed batch' });
    await waitFor(() => expect(apply).toBeEnabled());
    fireEvent.click(apply);
    await screen.findByText(/Saved 1 record states/);
    await waitFor(() => expect(screen.getByRole('button', { name: 'Undo last batch' })).toBeEnabled());
    fireEvent.click(screen.getByRole('button', { name: 'Export snapshot', exact: true }));
    expect(screen.getByRole('heading', { name: 'Export master-data snapshot' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Bulk changes', exact: true }));
    const undo = screen.getByRole('button', { name: 'Undo last batch' });
    await waitFor(() => expect(undo).toBeEnabled());
    fireEvent.click(undo);
    await waitFor(() => expect(bulkMasterState).toHaveBeenLastCalledWith('rooms', undoChanges, 'Undo the last availability batch'));
  });
});
