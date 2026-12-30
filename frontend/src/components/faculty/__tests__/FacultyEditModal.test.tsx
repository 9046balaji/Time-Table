import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { FacultyEditModal, FacultyFormData } from '../FacultyEditModal';

const fullAvailability = Object.fromEntries(
  ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'].map((day) => [day, Array.from({ length: 16 }, (_, index) => index + 1)]),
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
  subject_preferences_str: 'CS301, MA201',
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

    expect(screen.getByLabelText(/^Institutional Cadre/)).toHaveValue('CADRE_REGULAR_ASST_PROF');
    expect(screen.getByRole('button', { name: 'Close modal' })).toHaveClass('focus-visible:ring-2', 'motion-reduce:transition-none');
    expect(screen.getByLabelText(/^Admin Relief Hours/)).toHaveValue(0);
    expect(screen.getByLabelText('MON period 1: available')).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByLabelText('SUN period 16: available')).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByLabelText('Ranked subject preferences')).toHaveValue('CS301, MA201');
    expect(screen.getByText(/Availability state legend/i)).toBeInTheDocument();

    const availability = screen.getByRole('group', { name: 'Weekly teaching availability' });
    expect(availability.querySelectorAll('button[aria-label*="period"]')).toHaveLength(7 * 16);
    expect(availability.querySelector('.min-w-\\[900px\\]')).not.toBeInTheDocument();
    expect(availability).not.toHaveClass('overflow-x-auto');
    expect(screen.getByRole('group', { name: 'MON availability' })).toHaveClass('grid-cols-4');
    expect(screen.getByRole('group', { name: 'MON availability' })).toHaveClass('sm:grid-cols-[44px_repeat(16,minmax(0,1fr))]');
  });

  it('edits ranked subject preferences in strongest-first order', () => {
    const setFormData = vi.fn();
    render(
      <FacultyEditModal
        show
        onClose={vi.fn()}
        editingFaculty={{ id: 1, name: formData.name, designation: formData.designation }}
        formData={formData}
        setFormData={setFormData}
        onSave={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    fireEvent.change(screen.getByLabelText('Ranked subject preferences'), {
      target: { value: 'CS301, MA201, CS102' },
    });
    const update = setFormData.mock.calls[0][0] as FacultyFormData;
    expect(update.subject_preferences_str).toBe('CS301, MA201, CS102');
    expect(screen.getByText(/up to five subject codes from strongest to weakest/i)).toBeInTheDocument();
  });

  it('writes Sunday period 16 selection into the saved form state', () => {
    const setFormData = vi.fn();
    const sundayOnlyAtPeriodOne = { ...formData, availability: { ...fullAvailability, SUN: [1] } };
    render(
      <FacultyEditModal
        show
        onClose={vi.fn()}
        editingFaculty={{ id: 1, name: formData.name, designation: formData.designation }}
        formData={sundayOnlyAtPeriodOne}
        setFormData={setFormData}
        onSave={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    fireEvent.click(screen.getByLabelText('SUN period 16: unavailable'));
    const update = (setFormData.mock.calls[0][0] as (previous: FacultyFormData) => FacultyFormData)(sundayOnlyAtPeriodOne);
    expect(update.availability).toHaveProperty('schema_version', 2);
    expect('global' in update.availability && update.availability.global.SUN).toMatchObject({ '2': 'UNAVAILABLE' });
    expect('global' in update.availability && update.availability.global.SUN).not.toHaveProperty('16');
  });

  it('shows an omitted weekday as unrestricted and preserves the remaining periods when restricting one slot', () => {
    const setFormData = vi.fn();
    const partialAvailability = { ...fullAvailability };
    delete partialAvailability.SUN;
    render(
      <FacultyEditModal
        show
        onClose={vi.fn()}
        editingFaculty={{ id: 1, name: formData.name, designation: formData.designation }}
        formData={{ ...formData, availability: partialAvailability }}
        setFormData={setFormData}
        onSave={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(screen.getByLabelText('SUN period 1: available')).toHaveAttribute('aria-pressed', 'false');
    fireEvent.click(screen.getByLabelText('SUN period 1: available'));
    const update = (setFormData.mock.calls[0][0] as (previous: FacultyFormData) => FacultyFormData)({ ...formData, availability: partialAvailability });
    expect(update.availability).toHaveProperty('schema_version', 2);
    expect('global' in update.availability && update.availability.global.SUN).toEqual({ '1': 'PREFERRED' });
  });

  it('round-trips a configured Sunday P9–P16 grid without adding unconfigured cells', async () => {
    const onSave = vi.fn(async (event: React.FormEvent) => { event.preventDefault(); });
    const savedAvailability = vi.fn();
    function ControlledFacultyModal() {
      const [current, setCurrent] = React.useState<FacultyFormData>({
        ...formData,
        availability: { MON: [1, 2] },
      });
      return (
        <FacultyEditModal
          show
          onClose={vi.fn()}
          editingFaculty={{ id: 1, name: formData.name, designation: formData.designation }}
          formData={current}
          setFormData={setCurrent}
          onSave={async (event) => {
            onSave(event);
            savedAvailability(current.availability);
          }}
          availabilityPeriodsByDay={{ MON: [1, 2], SUN: [9, 10, 11, 12, 13, 14, 15, 16] }}
          availabilityGridStatus="ready"
        />
      );
    }

    render(<ControlledFacultyModal />);
    expect(screen.queryByLabelText('SUN period 8: available')).not.toBeInTheDocument();
    expect(screen.getByLabelText('SUN period 9: available')).toHaveAttribute('aria-pressed', 'false');

    fireEvent.click(screen.getByLabelText('SUN period 9: available'));
    fireEvent.click(screen.getByRole('button', { name: 'Save Faculty Dossier' }));

    await waitFor(() => expect(savedAvailability).toHaveBeenCalledWith({
      schema_version: 2,
      global: { MON: [1, 2], SUN: { '9': 'PREFERRED' } },
      scoped: {},
    }));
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
    const saveButton = screen.getByRole('button', { name: 'Saving…' });
    expect(saveButton).toBeDisabled();
    expect(saveButton.querySelector('svg')).toHaveClass('motion-reduce:animate-none');
  });
});
