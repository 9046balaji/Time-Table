import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { CurriculumEditModal } from '../CurriculumEditModal';

const subject = {
  id: 4,
  code: 'DS',
  full_name: 'Data Structures',
  lecture_hours: 3,
  tutorial_hours: 0,
  lab_hours: 0,
  slot_type: 'L',
  requires_consecutive: 2,
  gpu_required: false,
};

describe('CurriculumEditModal', () => {
  it('caps practical courses at two consecutive periods and bounds hour entry', async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(<CurriculumEditModal isOpen editingSubject={subject} onClose={vi.fn()} onSave={onSave} />);
    expect(screen.getByText('Up to 2 Consecutive Periods • Computer / GPU Lab')).toBeInTheDocument();
    fireEvent.click(screen.getByText('Practical Lab (P)'));
    const hours = screen.getByRole('spinbutton', { name: 'Practical hours per week' });
    expect(hours).toHaveAttribute('step', '1');
    fireEvent.change(hours, { target: { value: '99' } });
    expect(hours).toHaveValue(10);
    fireEvent.click(screen.getByRole('button', { name: 'Update Course Specification' }));
    await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ lab_hours: 10, requires_consecutive: 2 })));
  });

  it('opens, closes and reopens the same mounted dialog without changing hook order', () => {
    const props = { editingSubject: subject, onClose: vi.fn(), onSave: vi.fn() };
    const { rerender } = render(<CurriculumEditModal {...props} isOpen={false} />);
    rerender(<CurriculumEditModal {...props} isOpen />);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    rerender(<CurriculumEditModal {...props} isOpen={false} />);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    rerender(<CurriculumEditModal {...props} isOpen />);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('keeps the form open and announces a failed save', async () => {
    const onClose = vi.fn();
    const onSave = vi.fn().mockRejectedValue(new Error('Course code already exists.'));
    render(
      <CurriculumEditModal
        isOpen
        editingSubject={subject}
        onClose={onClose}
        onSave={onSave}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Update Course Specification' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Course code already exists.');
    expect(onSave).toHaveBeenCalledOnce();
    expect(onClose).not.toHaveBeenCalled();
  });

  it('disables repeated submissions while the save is pending', async () => {
    let resolveSave: (() => void) | undefined;
    const onSave = vi.fn(() => new Promise<void>((resolve) => { resolveSave = resolve; }));
    render(
      <CurriculumEditModal
        isOpen
        editingSubject={subject}
        onClose={vi.fn()}
        onSave={onSave}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Update Course Specification' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Saving…' })).toBeDisabled());
    resolveSave?.();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Update Course Specification' })).toBeEnabled());
  });
});
