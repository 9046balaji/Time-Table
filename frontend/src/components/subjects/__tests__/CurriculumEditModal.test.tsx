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

  it('disables entrance animation for users who request reduced motion', () => {
    render(<CurriculumEditModal isOpen editingSubject={subject} onClose={vi.fn()} onSave={vi.fn()} />);
    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveClass('motion-reduce:animate-none');
    expect(dialog.parentElement).toHaveClass('motion-reduce:animate-none');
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

    const error = await screen.findByRole('alert');
    expect(error).toHaveTextContent('Course code already exists.');
    expect(error).toHaveFocus();
    expect(onSave).toHaveBeenCalledOnce();
    expect(onClose).not.toHaveBeenCalled();
  });

  it('surfaces inconsistent persisted slot and lab fields and requires an explicit category choice', async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <CurriculumEditModal
        isOpen
        editingSubject={{ ...subject, is_lab: true, lab_hours: 2 }}
        onClose={vi.fn()}
        onSave={onSave}
      />,
    );

    expect(await screen.findByRole('alert')).toHaveTextContent('saved slot category, practical hours, and lab requirement disagree');
    expect(screen.getByRole('button', { name: /Theory Lecture \(L\)/ })).toHaveAttribute('aria-pressed', 'true');

    fireEvent.click(screen.getByRole('button', { name: 'Update Course Specification' }));
    expect(onSave).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /Practical Lab \(P\)/ }));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Update Course Specification' }));
    await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
      slot_type: 'P',
      is_lab: true,
      lab_hours: 2,
    })));
  });

  it('preserves supported special catalog categories and their lab fields when unchanged', async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <CurriculumEditModal
        isOpen
        editingSubject={{ ...subject, slot_type: 'LIBRARY', is_lab: true, lab_hours: 4 }}
        onClose={vi.fn()}
        onSave={onSave}
      />,
    );

    expect(screen.getByRole('status')).toHaveTextContent('Saved catalog category “LIBRARY” is preserved');
    fireEvent.change(screen.getByPlaceholderText('e.g. Data Structures & Algorithms'), { target: { value: 'Library Research' } });
    fireEvent.click(screen.getByRole('button', { name: 'Update Course Specification' }));

    await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
      slot_type: 'LIBRARY',
      is_lab: true,
      lab_hours: 4,
      full_name: 'Library Research',
    })));
  });

  it('allows editing an unknown legacy category without converting it or dropping lab data', async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <CurriculumEditModal
        isOpen
        editingSubject={{ ...subject, slot_type: 'LEGACY_CUSTOM', is_lab: true, lab_hours: 5 }}
        onClose={vi.fn()}
        onSave={onSave}
      />,
    );

    expect(screen.getByRole('status')).toHaveTextContent('Unknown legacy category “LEGACY_CUSTOM” will be kept unchanged');
    fireEvent.change(screen.getByPlaceholderText('e.g. Data Structures & Algorithms'), { target: { value: 'Updated title' } });
    fireEvent.click(screen.getByRole('button', { name: 'Update Course Specification' }));

    await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
      slot_type: 'LEGACY_CUSTOM',
      is_lab: true,
      lab_hours: 5,
      full_name: 'Updated title',
    })));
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
