import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiMocks = vi.hoisted(() => ({ getSubjectProfiles: vi.fn(), upsertSubjectProfile: vi.fn() }));
vi.mock('@/lib/api', () => ({ timetableApi: apiMocks }));

import { SubjectProfileEditor } from '../SubjectProfileEditor';

const subjects = [
  { id: 7, code: 'CS301L', full_name: 'FPGA Laboratory', lecture_hours: 0, tutorial_hours: 0, lab_hours: 2, is_lab: true, gpu_required: false, slot_type: 'P' },
  { id: 8, code: 'CS302', full_name: 'Computer Architecture', lecture_hours: 3, tutorial_hours: 0, lab_hours: 0, is_lab: false, gpu_required: false, slot_type: 'L' },
];

describe('SubjectProfileEditor', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.clearAllMocks();
    apiMocks.getSubjectProfiles.mockResolvedValue({ data: [{ subject_id: 7, delivery_modality: 'LABORATORY', required_equipment_tags: ['FPGA'], lab_batch_required: true }] });
    apiMocks.upsertSubjectProfile.mockResolvedValue({ data: {} });
  });

  it('loads persisted profile values and saves changes through the profile API', async () => {
    render(<SubjectProfileEditor subjectList={subjects} />);
    const modalitySelect = await screen.findByLabelText('Delivery modality');
    await waitFor(() => expect(modalitySelect).toHaveValue('LABORATORY'));
    expect(screen.getByPlaceholderText('e.g. FPGA, GPU, CHEMISTRY_LAB')).toHaveValue('FPGA');
    expect(screen.getByRole('checkbox')).toBeChecked();

    fireEvent.change(screen.getByLabelText('Delivery modality'), { target: { value: 'INTEGRATED_THEORY_LAB' } });
    fireEvent.change(screen.getByPlaceholderText('e.g. FPGA, GPU, CHEMISTRY_LAB'), { target: { value: 'FPGA, GPU' } });
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: 'Save profile' }));

    await waitFor(() => expect(apiMocks.upsertSubjectProfile).toHaveBeenCalledWith(7, {
      subject_id: 7,
      delivery_modality: 'INTEGRATED_THEORY_LAB',
      required_equipment_tags: ['FPGA', 'GPU'],
      lab_batch_required: false,
    }));
    expect(await screen.findByRole('status')).toHaveTextContent('Subject delivery profile saved.');
  });

  it('reloads profiles from the tenant-scoped API on request', async () => {
    render(<SubjectProfileEditor subjectList={subjects} />);
    await screen.findByLabelText('Delivery modality');
    fireEvent.click(screen.getByRole('button', { name: 'Reload profiles' }));
    await waitFor(() => expect(apiMocks.getSubjectProfiles).toHaveBeenCalledTimes(2));
  });

  it('does not expose editable defaults before the first profile load succeeds', async () => {
    const profiles = [{ subject_id: 7, delivery_modality: 'LABORATORY' as const, required_equipment_tags: ['FPGA'], lab_batch_required: true }];
    let resolveProfiles!: (response: { data: typeof profiles }) => void;
    apiMocks.getSubjectProfiles.mockReturnValueOnce(new Promise((resolve) => { resolveProfiles = resolve; }));
    render(<SubjectProfileEditor subjectList={subjects} />);

    expect(screen.getByRole('status')).toHaveTextContent('Loading subject delivery profiles');
    expect(screen.queryByLabelText('Delivery modality')).not.toBeInTheDocument();

    resolveProfiles({ data: profiles });
    await waitFor(() => expect(screen.getByLabelText('Delivery modality')).toHaveValue('LABORATORY'));
  });

  it('shows a retry state and keeps the form unavailable when initial profile loading fails', async () => {
    apiMocks.getSubjectProfiles.mockRejectedValueOnce(new Error('Network unavailable'));
    render(<SubjectProfileEditor subjectList={subjects} />);

    expect(await screen.findByRole('alert')).toHaveTextContent('Network unavailable');
    expect(screen.queryByLabelText('Delivery modality')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Retry loading profiles' }));

    await waitFor(() => expect(screen.getByLabelText('Delivery modality')).toHaveValue('LABORATORY'));
    expect(apiMocks.getSubjectProfiles).toHaveBeenCalledTimes(2);
  });

  it('preserves unsaved profile edits when changing the selected subject is canceled', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<SubjectProfileEditor subjectList={subjects} />);
    const modality = await screen.findByLabelText('Delivery modality');
    await waitFor(() => expect(modality).toHaveValue('LABORATORY'));
    fireEvent.change(modality, { target: { value: 'SEMINAR' } });

    fireEvent.change(screen.getByLabelText('Subject'), { target: { value: '8' } });

    expect(confirm).toHaveBeenCalled();
    expect(screen.getByLabelText('Subject')).toHaveValue('7');
    expect(screen.getByLabelText('Delivery modality')).toHaveValue('SEMINAR');
  });
});
