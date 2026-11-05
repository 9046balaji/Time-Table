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

    expect(await screen.findByRole('alert')).toHaveTextContent('Section name already exists.');
    expect(onSave).toHaveBeenCalledOnce();
    expect(onClose).not.toHaveBeenCalled();
  });
});
