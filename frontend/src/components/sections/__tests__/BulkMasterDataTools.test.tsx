import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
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
    localStorage.clear();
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

  it('disables task navigation while the bulk editor is loading records', async () => {
    let finishLoad!: (response: { data: never[] }) => void;
    getRooms.mockImplementationOnce(() => new Promise((resolve) => { finishLoad = resolve; }));
    render(<BulkMasterDataTools />);
    const importTab = screen.getByRole('button', { name: 'Import CSV', exact: true });
    fireEvent.click(screen.getByRole('button', { name: 'Bulk changes', exact: true }));

    await waitFor(() => expect(getRooms).toHaveBeenCalled());
    await waitFor(() => expect(importTab).toBeDisabled());
    await act(async () => { finishLoad({ data: [] }); });
    await waitFor(() => expect(importTab).toBeEnabled());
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

  it('shows cache freshness warnings without changing a committed import to a failure', async () => {
    importCSVData.mockResolvedValueOnce({ data: {
      success: true, imported_count: 1, valid_count: 1, total_rows: 1, errors: [],
      message: 'Successfully imported 1 faculty record.',
      warnings: ['Import committed, but one or more cached views may be stale.'],
    } });
    render(<BulkMasterDataTools />);
    const file = new File(['name,employee_id\nAda Lovelace,VF-1'], 'faculty.csv', { type: 'text/csv' });
    fireEvent.change(screen.getByLabelText('Choose CSV file'), { target: { files: [file] } });
    fireEvent.click(screen.getByRole('button', { name: 'Preview import' }));
    expect(await screen.findByText(/1 of 1 rows valid/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Import \d+ records?/ }));

    expect(await screen.findByText('Import complete')).toBeInTheDocument();
    expect(screen.getByText(/cached views may be stale/)).toBeInTheDocument();
  });

  it('keeps keyboard focus visible on the CSV picker and marks preview motion as reducible', async () => {
    let resolvePreview!: (value: { data: { entity_type: string; valid_count: number; total_rows: number; accepted_rows: number[]; errors: string[]; can_commit: boolean } }) => void;
    previewCSV.mockImplementationOnce(() => new Promise((resolve) => { resolvePreview = resolve; }));
    render(<BulkMasterDataTools />);
    const file = new File(['name,employee_id\nAda Lovelace,VF-1'], 'faculty.csv', { type: 'text/csv' });
    const input = screen.getByLabelText('Choose CSV file');
    fireEvent.change(input, { target: { files: [file] } });
    input.focus();

    expect(input).toHaveFocus();
    expect(input.closest('.it-upload')).not.toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'Preview import' }));
    const previewButton = await screen.findByRole('button', { name: 'Checking rows…' });
    expect(previewButton.querySelector('svg')).toHaveClass('motion-reduce:animate-none');
    await act(async () => {
      resolvePreview({ data: { entity_type: 'faculty', valid_count: 1, total_rows: 1, accepted_rows: [2], errors: [], can_commit: true } });
    });
  });

  it('keeps the snapshot object URL alive briefly so the browser can start the download', async () => {
    const objectUrl = 'blob:test-snapshot';
    exportMasterData.mockResolvedValueOnce({ data: new Blob(['{}'], { type: 'application/json' }) });
    const originalCreateDescriptor = Object.getOwnPropertyDescriptor(window.URL, 'createObjectURL');
    const originalRevokeDescriptor = Object.getOwnPropertyDescriptor(window.URL, 'revokeObjectURL');
    const createObjectUrl = vi.fn(() => objectUrl);
    const revokeObjectUrl = vi.fn();
    Object.defineProperty(window.URL, 'createObjectURL', { configurable: true, value: createObjectUrl });
    Object.defineProperty(window.URL, 'revokeObjectURL', { configurable: true, value: revokeObjectUrl });
    const schedule = vi.spyOn(window, 'setTimeout');
    const anchorClick = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);

    render(<BulkMasterDataTools />);
    fireEvent.click(screen.getByRole('button', { name: 'Export snapshot', exact: true }));
    fireEvent.click(screen.getByRole('button', { name: 'Download JSON snapshot' }));

    expect(await screen.findByText('Master-data snapshot downloaded.')).toBeInTheDocument();
    expect(createObjectUrl).toHaveBeenCalledWith(expect.any(Blob));
    expect(schedule).toHaveBeenCalledWith(expect.any(Function), 1000);
    expect(revokeObjectUrl).not.toHaveBeenCalled();

    await new Promise<void>((resolve) => window.setTimeout(resolve, 1100));
    expect(revokeObjectUrl).toHaveBeenCalledWith(objectUrl);

    schedule.mockRestore();
    anchorClick.mockRestore();
    if (originalCreateDescriptor) Object.defineProperty(window.URL, 'createObjectURL', originalCreateDescriptor);
    else Reflect.deleteProperty(window.URL, 'createObjectURL');
    if (originalRevokeDescriptor) Object.defineProperty(window.URL, 'revokeObjectURL', originalRevokeDescriptor);
    else Reflect.deleteProperty(window.URL, 'revokeObjectURL');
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

  it('does not present a record-load failure as a successful empty search', async () => {
    getRooms.mockRejectedValueOnce(new Error('The record service is unavailable.'));
    render(<BulkMasterDataTools />);
    fireEvent.click(screen.getByRole('button', { name: 'Bulk changes', exact: true }));

    expect(await screen.findByText('Records are unavailable until the load succeeds. Retry to continue.')).toBeInTheDocument();
    expect(screen.getByText('The record service is unavailable.')).toBeInTheDocument();
    expect(screen.queryByText('No matching records. Try a different search.')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Reload records' })).toBeInTheDocument();
  });

  it('distinguishes a successful empty record list from a search with no matches', async () => {
    getRooms.mockResolvedValueOnce({ data: [] });
    render(<BulkMasterDataTools />);
    fireEvent.click(screen.getByRole('button', { name: 'Bulk changes', exact: true }));

    expect(await screen.findByText('No records are available for this record type.')).toBeInTheDocument();
    expect(screen.queryByText('No matching records. Try a different search.')).not.toBeInTheDocument();
  });
});
