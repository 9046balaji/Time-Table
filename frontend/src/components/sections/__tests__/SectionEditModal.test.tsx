import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { SectionEditModal } from '../SectionEditModal';

vi.mock('@/lib/api', () => ({
  timetableApi: {
    getBranches: vi.fn().mockResolvedValue({ data: [{ id: 1, dept_id: 1, code: 'AIML', name: 'Artificial Intelligence and Machine Learning' }] }),
    getAcademicYears: vi.fn().mockResolvedValue({ data: [{ id: 1, year: 2026, semester: 1, label: '2026-27 Sem I', is_current: true }] }),
    getRooms: vi.fn().mockResolvedValue({ data: [] }),
  },
}));

const section = {
  id: 9,
  name: 'II AIML-A',
  label: 'A',
  branch_id: 1,
  year_level: 2,
  strength: 66,
  academic_year_id: 1,
  is_active: true,
};

describe('SectionEditModal', () => {
  it('opens, closes and reopens the same mounted dialog without changing hook order', async () => {
    const props = { editingSection: section, onClose: vi.fn(), onSave: vi.fn() };
    const { rerender } = render(<SectionEditModal {...props} isOpen={false} />);
    rerender(<SectionEditModal {...props} isOpen />);
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    rerender(<SectionEditModal {...props} isOpen={false} />);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    rerender(<SectionEditModal {...props} isOpen />);
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
  });

  it('disables entrance animation for users who request reduced motion', async () => {
    render(<SectionEditModal isOpen editingSection={section} onClose={vi.fn()} onSave={vi.fn()} />);
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveClass('motion-reduce:animate-none');
    expect(dialog.parentElement).toHaveClass('motion-reduce:animate-none');
  });

  it('keeps the form open and announces a failed save', async () => {
    const onClose = vi.fn();
    const onSave = vi.fn().mockRejectedValue(new Error('Section name already exists.'));
    render(
      <SectionEditModal
        isOpen
        editingSection={section}
        onClose={onClose}
        onSave={onSave}
      />,
    );

    expect(await screen.findByRole('option', { name: /AIML/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Update Section Cohort' }));

    const error = await screen.findByRole('alert');
    expect(error).toHaveTextContent('Section name already exists.');
    expect(error).toHaveFocus();
    expect(onSave).toHaveBeenCalledOnce();
    expect(onClose).not.toHaveBeenCalled();
  });

  it('does not infer missing branch or academic period when editing a saved section', async () => {
    render(
      <SectionEditModal
        isOpen
        editingSection={{ ...section, branch_id: null, academic_year_id: null }}
        onClose={vi.fn()}
        onSave={vi.fn()}
      />,
    );

    expect(await screen.findByRole('option', { name: /Artificial Intelligence and Machine Learning/ })).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Branch / program' })).toHaveValue('');
    expect(screen.getByRole('combobox', { name: 'Academic period' })).toHaveValue('');
  });

  it('preserves recorded zero strength instead of replacing it with an ACSE quota', async () => {
    render(
      <SectionEditModal
        isOpen
        editingSection={{ ...section, strength: 0 }}
        onClose={vi.fn()}
        onSave={vi.fn()}
      />,
    );

    expect(await screen.findByText('0 Enrolled Students')).toBeInTheDocument();
    expect(screen.queryByText('66 Enrolled Students')).not.toBeInTheDocument();
  });
});
