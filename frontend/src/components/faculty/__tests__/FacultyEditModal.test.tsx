import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { FacultyEditModal, FacultyFormData } from '../FacultyEditModal';

const fullAvailability = Object.fromEntries(
  ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'].map((day) => [day, [1, 2, 3, 4, 5, 6, 7, 8]]),
);

const formData: FacultyFormData = {
  name: 'Dr. Test Faculty',
  employee_id: 'VF-TEST-001',
  designation: 'Assistant Professor',
  cadre: 'CADRE_REGULAR_ASST_PROF',
  admin_role: '',
  relief_hours: 0,
  phone: '',
  email: '',
  max_hours_per_week: 16,
  max_daily_classes: 5,
  is_external: false,
  subjects_taught_str: 'AI',
  availability: fullAvailability,
};

describe('FacultyEditModal', () => {
  it('renders persisted policy fields and an accessible availability matrix', () => {
    render(
      <FacultyEditModal
        show
        onClose={vi.fn()}
        editingFaculty={{ id: 1, name: formData.name, designation: formData.designation }}
        formData={formData}
        setFormData={vi.fn()}
        onSave={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(screen.getByLabelText('Institutional Cadre')).toHaveValue('CADRE_REGULAR_ASST_PROF');
    expect(screen.getByLabelText('Admin Relief')).toHaveValue(0);
    expect(screen.getByLabelText('MON period 1 available')).toBeChecked();
    expect(screen.getByText(/Course expertise is derived from curriculum assignments/i)).toBeInTheDocument();
  });

  it('shows a single inline delete confirmation before calling the mutation', () => {
    const onDelete = vi.fn().mockResolvedValue(undefined);
    render(
      <FacultyEditModal
        show
        onClose={vi.fn()}
        editingFaculty={{ id: 1, name: formData.name, designation: formData.designation }}
        formData={formData}
        setFormData={vi.fn()}
        onSave={vi.fn().mockResolvedValue(undefined)}
        onDelete={onDelete}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Delete Instructor' }));
    expect(onDelete).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirm delete' }));
    expect(onDelete).toHaveBeenCalledTimes(1);
  });

  it('keeps mutation errors visible and disables save while pending', () => {
    render(
      <FacultyEditModal
        show
        onClose={vi.fn()}
        editingFaculty={{ id: 1, name: formData.name, designation: formData.designation }}
        formData={formData}
        setFormData={vi.fn()}
        onSave={vi.fn().mockResolvedValue(undefined)}
        isSaving
        mutationError="The faculty record was not saved."
      />,
    );

    expect(screen.getByRole('alert')).toHaveTextContent('The faculty record was not saved.');
    expect(screen.getByRole('button', { name: 'Saving…' })).toBeDisabled();
  });
});
