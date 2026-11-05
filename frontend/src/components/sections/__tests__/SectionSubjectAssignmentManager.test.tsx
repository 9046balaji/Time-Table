import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { getSectionSubjectAssignments, batchAssignSectionSubject, cloneSectionSubjectAssignments, deleteSectionSubjectAssignment } = vi.hoisted(() => ({
  getSectionSubjectAssignments: vi.fn(),
  batchAssignSectionSubject: vi.fn(),
  cloneSectionSubjectAssignments: vi.fn(),
  deleteSectionSubjectAssignment: vi.fn(),
}));

vi.mock('@/lib/api', () => ({
  timetableApi: { getSectionSubjectAssignments, batchAssignSectionSubject, cloneSectionSubjectAssignments, deleteSectionSubjectAssignment },
}));

import { SectionSubjectAssignmentManager } from '../SectionSubjectAssignmentManager';

const sections = [
  { id: 7, name: 'II AIML-A', label: 'A', branch_id: 1, year_level: 2, strength: 60, academic_year_id: 1, is_active: true },
  { id: 8, name: 'II AIML-B', label: 'B', branch_id: 1, year_level: 2, strength: 60, academic_year_id: 1, is_active: true },
];
const faculty = [{ id: 12, name: 'Dr. Ada Lovelace', designation: 'Professor', max_hours_per_week: 12, max_daily_classes: 5 }];
const subjects = [{ id: 21, code: 'CS101', full_name: 'Foundations of Computing', lecture_hours: 3, tutorial_hours: 1, lab_hours: 0, is_lab: false, gpu_required: false, slot_type: 'L' }];

describe('SectionSubjectAssignmentManager', () => {
  afterEach(() => vi.unstubAllGlobals());

  beforeEach(() => {
    vi.clearAllMocks();
    getSectionSubjectAssignments.mockResolvedValue({ data: [] });
    batchAssignSectionSubject.mockResolvedValue({ data: {} });
    cloneSectionSubjectAssignments.mockResolvedValue({ data: { copied_assignments: 9, total_slots: 36 } });
    deleteSectionSubjectAssignment.mockResolvedValue({ data: null });
  });

  it('loads the selected section curriculum and persists a new course assignment', async () => {
    render(
      <SectionSubjectAssignmentManager
        sectionList={sections}
        facultyList={faculty}
        subjectList={subjects}
      />,
    );

    expect(await screen.findByText(/No courses are assigned/)).toBeInTheDocument();
    expect(getSectionSubjectAssignments).toHaveBeenCalledWith({ section_id: 7 });

    fireEvent.change(screen.getByRole('combobox', { name: 'Course' }), { target: { value: '21' } });
    fireEvent.change(screen.getByRole('combobox', { name: 'Lecture faculty for new course' }), { target: { value: '12' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add course to section' }));

    await waitFor(() => expect(batchAssignSectionSubject).toHaveBeenCalledWith({
      section_id: 7,
      subject_id: 21,
      lecture_slots_needed: 3,
      tutorial_slots_needed: 1,
      lab_slots_needed: 0,
      lecture_faculty_id: 12,
      tutorial_faculty_id: null,
      lab_lead_faculty_id: null,
      lab_co_faculty_ids: [],
    }));
    expect(await screen.findByRole('status')).toHaveTextContent('Course added to this section.');
    expect(getSectionSubjectAssignments).toHaveBeenCalledTimes(4);
  });

  it('keeps the assignment visible and reports a failed write', async () => {
    getSectionSubjectAssignments.mockResolvedValue({
      data: [{
        id: 2,
        section_id: 7,
        section_name: 'II AIML-A',
        subject_id: 21,
        subject_code: 'CS101',
        subject_name: 'Foundations of Computing',
        lecture_faculty_id: null,
        tutorial_faculty_id: null,
        lab_lead_faculty_id: null,
        lab_co_faculty_ids: [],
        lecture_slots_needed: 3,
        tutorial_slots_needed: 0,
        lab_slots_needed: 0,
        total_slots: 3,
      }],
    });
    batchAssignSectionSubject.mockRejectedValue(new Error('Weekly quota exceeded.'));

    render(
      <SectionSubjectAssignmentManager
        sectionList={sections}
        facultyList={faculty}
        subjectList={subjects}
      />,
    );

    await waitFor(() => expect(getSectionSubjectAssignments).toHaveBeenCalled());
    expect(await screen.findByText(/Foundations of Computing/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Save assignment' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Weekly quota exceeded.');
    expect(screen.getByText(/Foundations of Computing/)).toBeInTheDocument();
  });

  it('copies a curriculum template from a matching branch and year', async () => {
    render(
      <SectionSubjectAssignmentManager
        sectionList={sections}
        facultyList={faculty}
        subjectList={subjects}
      />,
    );

    expect(await screen.findByText(/No courses are assigned/)).toBeInTheDocument();
    fireEvent.change(screen.getByRole('combobox', { name: 'Curriculum template section' }), { target: { value: '8' } });
    fireEvent.click(screen.getByRole('button', { name: 'Copy curriculum template' }));

    await waitFor(() => expect(cloneSectionSubjectAssignments).toHaveBeenCalledWith(8, 7));
    expect(await screen.findByText('Copied 9 course assignments (36 slots) from the selected template.')).toBeInTheDocument();
  });

  it('lets the user switch away from the initial section without snapping back', async () => {
    render(<SectionSubjectAssignmentManager sectionList={sections} facultyList={faculty} subjectList={subjects} initialSectionId={8} />);
    expect(await screen.findByText(/No courses are assigned/)).toBeInTheDocument();
    fireEvent.change(screen.getByRole('combobox', { name: 'Student section' }), { target: { value: '7' } });
    await waitFor(() => expect(getSectionSubjectAssignments).toHaveBeenCalledWith({ section_id: 7 }));
    expect(screen.getByRole('combobox', { name: 'Student section' })).toHaveValue('7');
  });

  it('removes a course mapping after confirmation and refreshes the section curriculum', async () => {
    const row = {
      id: 2,
      section_id: 7,
      section_name: 'II AIML-A',
      subject_id: 21,
      subject_code: 'CS101',
      subject_name: 'Foundations of Computing',
      lecture_faculty_id: null,
      tutorial_faculty_id: null,
      lab_lead_faculty_id: null,
      lab_co_faculty_ids: [],
      lecture_slots_needed: 3,
      tutorial_slots_needed: 0,
      lab_slots_needed: 0,
      total_slots: 3,
    };
    getSectionSubjectAssignments.mockResolvedValue({ data: [row] });
    vi.stubGlobal('confirm', vi.fn(() => true));
    render(<SectionSubjectAssignmentManager sectionList={sections} facultyList={faculty} subjectList={subjects} />);

    await waitFor(() => expect(getSectionSubjectAssignments).toHaveBeenCalledWith({ section_id: 7 }));
    expect(await screen.findByRole('button', { name: 'Remove CS101 assignment' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Remove CS101 assignment' }));

    await waitFor(() => expect(deleteSectionSubjectAssignment).toHaveBeenCalledWith(2));
    expect(await screen.findByText('CS101 removed from the section curriculum.')).toBeInTheDocument();
  });
});
