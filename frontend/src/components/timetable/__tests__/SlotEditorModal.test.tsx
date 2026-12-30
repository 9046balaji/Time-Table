import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { SlotEditorModal, type SlotEditorCalendarCoordinate } from '../SlotEditorModal';

const configuredSection = {
  id: 17,
  name: 'NORTH-ENG-A',
  strength: 42,
  academic_year_id: 305,
  shift_code: 'EVENING',
} as any;

const configuredSubjects = [{ id: 9, code: 'BIO-501', full_name: 'Biology Systems' }] as any;
const configuredRooms = [{ id: 21, code: 'BIO-LAB-X', room_type: 'computer_lab', capacity: 32 }] as any;

const eveningCalendar: SlotEditorCalendarCoordinate[] = [
  { day: 'SUN', period: 10, start_time: '08:30:00', end_time: '09:15:00' },
  { day: 'SUN', period: 11, start_time: '09:15:00', end_time: '09:30:00', is_blocked: true },
  { day: 'SUN', period: 12, start_time: '09:30:00', end_time: '10:15:00' },
  { day: 'WED', period: 4, start_time: '17:00:00', end_time: '17:50:00' },
];

describe('SlotEditorModal tenant calendar and identity', () => {
  it('does not invent a version, section, calendar, subject, room, day, or period', () => {
    const onSaveSlot = vi.fn();
    render(
      <SlotEditorModal
        isOpen
        onClose={vi.fn()}
        slot={null}
        sectionsList={[]}
        onSaveSlot={onSaveSlot}
      />,
    );

    expect(screen.getByRole('option', { name: 'No active sections available' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Select a configured day' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Select a configured period' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'No configured subjects available' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'No configured rooms available' })).toBeInTheDocument();
    expect(screen.getByText(/A verified calendar for this timetable version and section shift is required/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Save & Apply Slot/i })).toBeDisabled();
    fireEvent.submit(screen.getByRole('dialog').querySelector('form')!);
    expect(onSaveSlot).not.toHaveBeenCalled();
  });

  it('shows a loading state and keeps saving disabled while the version calendar loads', () => {
    render(
      <SlotEditorModal
        isOpen
        onClose={vi.fn()}
        slot={null}
        versionId={77}
        calendarState="loading"
        sectionsList={[configuredSection]}
        subjectList={configuredSubjects}
        roomList={configuredRooms}
        onSaveSlot={vi.fn()}
      />,
    );

    expect(screen.getByRole('status')).toHaveTextContent(/Loading the selected timetable version’s calendar/i);
    expect(screen.getByRole('button', { name: /Save & Apply Slot/i })).toBeDisabled();
  });

  it('uses only teaching coordinates and labels them with the selected shift calendar times', () => {
    render(
      <SlotEditorModal
        isOpen
        onClose={vi.fn()}
        slot={null}
        versionId={77}
        calendarState="verified"
        calendarShiftCode="EVENING"
        calendarAcademicYearId={305}
        calendarCoordinates={eveningCalendar}
        sectionsList={[configuredSection]}
        subjectList={configuredSubjects}
        roomList={configuredRooms}
        onSaveSlot={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText(/Target Section/i), { target: { value: 'NORTH-ENG-A' } });
    fireEvent.change(screen.getByLabelText(/Academic Day/i), { target: { value: 'SUN' } });

    const dayOptions = Array.from(screen.getByLabelText(/Academic Day/i).querySelectorAll('option'))
      .map((option) => option.value)
      .filter(Boolean);
    expect(dayOptions).toEqual(['SUN', 'WED']);
    expect(screen.getByRole('option', { name: 'Period 10 (08:30–09:15)' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Period 12 (09:30–10:15)' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: /Period 11/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('option', { name: /Period 1 \(/ })).not.toBeInTheDocument();
  });

  it('blocks a section whose academic period does not match the selected version calendar', () => {
    render(
      <SlotEditorModal
        isOpen
        onClose={vi.fn()}
        slot={null}
        versionId={77}
        calendarState="verified"
        calendarShiftCode="EVENING"
        calendarAcademicYearId={999}
        calendarCoordinates={eveningCalendar}
        sectionsList={[configuredSection]}
        subjectList={configuredSubjects}
        roomList={configuredRooms}
        onSaveSlot={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText(/Target Section/i), { target: { value: 'NORTH-ENG-A' } });

    expect(screen.getByText(/different or unverified academic period/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Save & Apply Slot/i })).toBeDisabled();
  });

  it('saves only a configured section and valid tenant calendar coordinate', async () => {
    const onSaveSlot = vi.fn();
    render(
      <SlotEditorModal
        isOpen
        onClose={vi.fn()}
        slot={null}
        versionId={77}
        calendarState="verified"
        calendarShiftCode="EVENING"
        calendarAcademicYearId={305}
        calendarCoordinates={eveningCalendar}
        sectionsList={[configuredSection]}
        subjectList={configuredSubjects}
        roomList={configuredRooms}
        onSaveSlot={onSaveSlot}
      />,
    );

    fireEvent.change(screen.getByLabelText(/Target Section/i), { target: { value: 'NORTH-ENG-A' } });
    fireEvent.change(screen.getByLabelText(/Academic Day/i), { target: { value: 'SUN' } });
    fireEvent.change(screen.getByLabelText(/Period Slot/i), { target: { value: '12' } });
    fireEvent.change(screen.getByLabelText(/Course Subject/i), { target: { value: 'BIO-501' } });
    fireEvent.change(screen.getByLabelText(/Room \/ Venue/i), { target: { value: 'BIO-LAB-X' } });
    fireEvent.change(screen.getByLabelText(/Subject Type & Slot Span/i), { target: { value: 'L' } });
    fireEvent.click(screen.getByRole('button', { name: /Save & Apply Slot/i }));

    await waitFor(() => expect(onSaveSlot).toHaveBeenCalledWith(
      expect.objectContaining({
        version_id: 77,
        section_name: 'NORTH-ENG-A',
        subject_code: 'BIO-501',
        room_code: 'BIO-LAB-X',
        day: 'SUN',
        period: 12,
      }),
    ));
  });

  it('does not allow a practical span to cross a configured gap or break', () => {
    render(
      <SlotEditorModal
        isOpen
        onClose={vi.fn()}
        slot={null}
        versionId={77}
        calendarState="verified"
        calendarShiftCode="EVENING"
        calendarAcademicYearId={305}
        calendarCoordinates={[
          { day: 'SUN', period: 2, start_time: '09:00:00', end_time: '10:00:00' },
          { day: 'SUN', period: 3, start_time: '10:15:00', end_time: '11:15:00' },
        ]}
        sectionsList={[configuredSection]}
        subjectList={configuredSubjects}
        roomList={configuredRooms}
        onSaveSlot={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText(/Target Section/i), { target: { value: 'NORTH-ENG-A' } });
    fireEvent.change(screen.getByLabelText(/Academic Day/i), { target: { value: 'SUN' } });
    fireEvent.change(screen.getByLabelText(/Period Slot/i), { target: { value: '2' } });
    fireEvent.change(screen.getByLabelText(/Course Subject/i), { target: { value: 'BIO-501' } });
    fireEvent.change(screen.getByLabelText(/Room \/ Venue/i), { target: { value: 'BIO-LAB-X' } });
    fireEvent.change(screen.getByLabelText(/Subject Type & Slot Span/i), { target: { value: 'P' } });

    expect(screen.getByRole('alert')).toHaveTextContent(/requires the next configured teaching period/i);
    expect(screen.getByRole('button', { name: /Save & Apply Slot/i })).toBeDisabled();
  });

  it('blocks duplicate display names that the name-based edit API cannot distinguish', () => {
    render(
      <SlotEditorModal
        isOpen
        onClose={vi.fn()}
        slot={null}
        sectionsList={[
          { ...configuredSection, id: 17 },
          { ...configuredSection, id: 29 },
        ]}
        onSaveSlot={vi.fn()}
      />,
    );

    expect(screen.getAllByRole('option', { name: /duplicate name; selection unavailable/i })).toHaveLength(2);
    expect(screen.getByRole('button', { name: /Save & Apply Slot/i })).toBeDisabled();
  });
});
