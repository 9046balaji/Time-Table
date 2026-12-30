import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { getSectionSubjectAssignments, batchAssignSectionSubject, cloneSectionSubjectAssignments, deleteSectionSubjectAssignment, getBranches, getAcademicYears, getSectionEffectiveConfig } = vi.hoisted(() => ({
  getSectionSubjectAssignments: vi.fn(),
  batchAssignSectionSubject: vi.fn(),
  cloneSectionSubjectAssignments: vi.fn(),
  deleteSectionSubjectAssignment: vi.fn(),
  getBranches: vi.fn(), getAcademicYears: vi.fn(),
  getSectionEffectiveConfig: vi.fn(),
}));

vi.mock('@/lib/api', () => ({
  timetableApi: { getSectionSubjectAssignments, batchAssignSectionSubject, cloneSectionSubjectAssignments, deleteSectionSubjectAssignment, getBranches, getAcademicYears },
}));

vi.mock('@/lib/institutionsApi', () => ({
  institutionsApi: { getSectionEffectiveConfig },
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
    window.localStorage.clear();
    getSectionSubjectAssignments.mockResolvedValue({ data: [] });
    batchAssignSectionSubject.mockResolvedValue({ data: {} });
    cloneSectionSubjectAssignments.mockResolvedValue({ data: { copied_assignments: 9, total_slots: 36 } });
    deleteSectionSubjectAssignment.mockResolvedValue({ data: null });
    getBranches.mockResolvedValue({ data: [] });
    getAcademicYears.mockResolvedValue({ data: [] });
    getSectionEffectiveConfig.mockResolvedValue({ data: { practical_policy: { configured: false, max_block_size: null } } });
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
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Add course', exact: true }));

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
    fireEvent.click(screen.getByRole('button', { name: 'Edit CS101 assignment' }));
    fireEvent.click(screen.getByRole('button', { name: 'Save assignment' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Weekly quota exceeded.');
    expect(screen.getByRole('dialog')).toHaveTextContent('Foundations of Computing');
  });

  it('does not enforce an unapproved hard-coded section quota when adding curriculum demand', async () => {
    getSectionSubjectAssignments.mockResolvedValue({ data: [{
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
      lecture_slots_needed: 35,
      tutorial_slots_needed: 0,
      lab_slots_needed: 0,
      total_slots: 35,
    }] });
    const availableSubjects = [...subjects, { id: 22, code: 'CS102', full_name: 'Systems Design', lecture_hours: 4, tutorial_hours: 0, lab_hours: 0, is_lab: false, gpu_required: false, slot_type: 'L' }];

    render(<SectionSubjectAssignmentManager sectionList={sections} facultyList={faculty} subjectList={availableSubjects} />);
    const weeklyDemandLabel = await screen.findByText('Weekly demand');
    expect(weeklyDemandLabel.parentElement).toHaveTextContent('35periods');
    expect(screen.queryByText(/above this section’s weekly limit/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Add course', exact: true }));
    fireEvent.change(screen.getByRole('combobox', { name: 'Course' }), { target: { value: '22' } });

    const submit = screen.getByRole('button', { name: 'Add course to section' });
    expect(submit).toBeEnabled();
    fireEvent.click(submit);

    await waitFor(() => expect(batchAssignSectionSubject).toHaveBeenCalledWith(expect.objectContaining({
      section_id: 7,
      subject_id: 22,
      lecture_slots_needed: 4,
    })));
  });

  it('labels the summary count as courses needing instructor links', async () => {
    getSectionSubjectAssignments.mockResolvedValue({ data: [{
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
    }] });

    render(<SectionSubjectAssignmentManager sectionList={sections} facultyList={faculty} subjectList={subjects} />);

    expect(await screen.findByText('Courses needing links')).toBeInTheDocument();
    expect(screen.getByText('Courses needing links').parentElement).toHaveTextContent('1');
  });

  it('does not invent an instructor workload cap when the persisted cap is missing', async () => {
    getSectionSubjectAssignments.mockResolvedValue({ data: [{
      id: 6,
      section_id: 7,
      section_name: 'II AIML-A',
      subject_id: 21,
      subject_code: 'CS101',
      subject_name: 'Foundations of Computing',
      lecture_faculty_id: 13,
      tutorial_faculty_id: null,
      lab_lead_faculty_id: null,
      lab_co_faculty_ids: [],
      lecture_slots_needed: 17,
      tutorial_slots_needed: 0,
      lab_slots_needed: 0,
      total_slots: 17,
    }] });
    const facultyWithMissingCap = [{ id: 13, name: 'Dr. Cap Not Recorded' }];

    render(<SectionSubjectAssignmentManager sectionList={sections} facultyList={facultyWithMissingCap} subjectList={subjects} />);

    const workloadSummary = await screen.findByText('0 linked instructors above cap');
    expect(workloadSummary).toBeInTheDocument();
  });

  it('includes a new course draft instructor in the section workload review', async () => {
    getSectionSubjectAssignments.mockResolvedValue({ data: [] });
    const facultyNearCap = [{ ...faculty[0], max_hours_per_week: 2 }];
    render(<SectionSubjectAssignmentManager sectionList={sections} facultyList={facultyNearCap} subjectList={subjects} />);

    expect(await screen.findByText(/No courses are assigned/)).toBeInTheDocument();
    expect(screen.getByText('0 linked instructors above cap')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Add course', exact: true }));
    fireEvent.change(screen.getByRole('combobox', { name: 'Course' }), { target: { value: '21' } });
    fireEvent.change(screen.getByRole('combobox', { name: 'Lecture faculty for new course' }), { target: { value: '12' } });

    expect(await screen.findByText('1 linked instructors above cap')).toBeInTheDocument();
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
    fireEvent.click(screen.getByText('Copy a curriculum template'));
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

  it('keeps loaded courses intact when the already-selected section is re-selected', async () => {
    const row = {
      id: 2, section_id: 7, section_name: 'II AIML-A', subject_id: 21, subject_code: 'CS101',
      subject_name: 'Foundations of Computing', lecture_faculty_id: 12, tutorial_faculty_id: null,
      lab_lead_faculty_id: null, lab_co_faculty_ids: [], lecture_slots_needed: 3,
      tutorial_slots_needed: 0, lab_slots_needed: 0, total_slots: 3,
    };
    getSectionSubjectAssignments.mockResolvedValue({ data: [row] });
    render(<SectionSubjectAssignmentManager sectionList={sections} facultyList={faculty} subjectList={subjects} initialSectionId={7} />);
    expect(await screen.findByText('Foundations of Computing')).toBeInTheDocument();
    fireEvent.change(screen.getByRole('combobox', { name: 'Student section' }), { target: { value: '7' } });
    expect(screen.getByText('Foundations of Computing')).toBeInTheDocument();
  });

  it('clears readiness course focus when switching to a different section', async () => {
    const firstSectionCourse = {
      id: 31, section_id: 7, section_name: 'II AIML-A', subject_id: 21,
      subject_code: 'CS101', subject_name: 'Course in section A', lecture_faculty_id: 12,
      tutorial_faculty_id: null, lab_lead_faculty_id: null, lab_co_faculty_ids: [],
      lecture_slots_needed: 3, tutorial_slots_needed: 0, lab_slots_needed: 0, total_slots: 3,
    };
    const secondSectionCourse = {
      ...firstSectionCourse, id: 32, section_id: 8, section_name: 'II AIML-B', subject_id: 22,
      subject_code: 'CS102', subject_name: 'Course in section B',
    };
    getSectionSubjectAssignments.mockImplementation((params?: { section_id?: number }) => Promise.resolve({
      data: params?.section_id === 7 ? [firstSectionCourse] : params?.section_id === 8 ? [secondSectionCourse] : [firstSectionCourse, secondSectionCourse],
    }));

    render(<SectionSubjectAssignmentManager sectionList={sections} facultyList={faculty} subjectList={subjects} initialSectionId={7} initialCourseId={21} />);
    expect(await screen.findByText('Course in section A')).toBeInTheDocument();

    fireEvent.change(screen.getByRole('combobox', { name: 'Student section' }), { target: { value: '8' } });

    expect(await screen.findByText('Course in section B')).toBeInTheDocument();
    expect(screen.queryByText('No matching courses')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Clear issue focus/ })).not.toBeInTheDocument();
  });

  it('shows when section filters are active and resets them without changing the selected section', async () => {
    render(<SectionSubjectAssignmentManager sectionList={sections} facultyList={faculty} subjectList={subjects} />);
    expect(await screen.findByText(/No courses are assigned/)).toBeInTheDocument();

    fireEvent.change(screen.getByRole('combobox', { name: 'Year level' }), { target: { value: '4' } });
    expect(screen.getByLabelText('1 active section filters')).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Student section' }).querySelectorAll('option')).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'Reset section filters' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Reset section filters' }));
    expect(screen.getByRole('combobox', { name: 'Year level' })).toHaveValue('');
    expect(screen.getByRole('combobox', { name: 'Student section' })).toHaveValue('7');
    expect(screen.getByRole('combobox', { name: 'Student section' }).querySelectorAll('option')).toHaveLength(2);
    expect(screen.queryByRole('button', { name: 'Reset section filters' })).not.toBeInTheDocument();
  });

  it('automatically switches to the first matching section when filters change and there are no unsaved edits', async () => {
    const mixedSections = [
      sections[0],
      { id: 9, name: 'IV AIML-A', label: 'A', branch_id: 1, year_level: 4, strength: 60, academic_year_id: 1, is_active: true },
    ];
    render(<SectionSubjectAssignmentManager sectionList={mixedSections} facultyList={faculty} subjectList={subjects} initialSectionId={7} />);
    expect(await screen.findByText(/No courses are assigned/)).toBeInTheDocument();
    fireEvent.change(screen.getByRole('combobox', { name: 'Year level' }), { target: { value: '4' } });
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Student section' })).toHaveValue('9'));
    expect(screen.queryByRole('option', { name: /outside filter/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Switch to IV AIML-A' })).not.toBeInTheDocument();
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
    fireEvent.click(await screen.findByRole('button', { name: 'Edit CS101 assignment' }));
    expect(screen.getByRole('button', { name: 'Remove CS101 assignment' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Remove CS101 assignment' }));

    await waitFor(() => expect(deleteSectionSubjectAssignment).toHaveBeenCalledWith(2));
    expect(await screen.findByText('CS101 removed from the section curriculum.')).toBeInTheDocument();
  });

  it('allows changes above an unverified quota and preserves its lab override', async () => {
    const row = { id: 2, section_id: 7, section_name: 'II AIML-A', subject_id: 21, subject_code: 'CS101', subject_name: 'Foundations of Computing', lecture_slots_needed: 37, tutorial_slots_needed: 0, lab_slots_needed: 0, lecture_faculty_id: null, tutorial_faculty_id: null, lab_lead_faculty_id: null, lab_co_faculty_ids: [], lab_consecutive_override: 1, total_slots: 37 };
    getSectionSubjectAssignments.mockResolvedValue({ data: [row] });
    render(<SectionSubjectAssignmentManager sectionList={sections} facultyList={faculty} subjectList={subjects} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Edit CS101 assignment' }));
    const save = screen.getByRole('button', { name: 'Save assignment' });
    expect(save).toBeEnabled();
    fireEvent.change(screen.getByLabelText('CS101 lecture slots'), { target: { value: '38' } });
    expect(save).toBeEnabled();
    fireEvent.change(screen.getByLabelText('CS101 faculty for lectures'), { target: { value: '12' } });
    fireEvent.click(save);
    await waitFor(() => expect(batchAssignSectionSubject).toHaveBeenCalledWith(expect.objectContaining({ lecture_slots_needed: 38, lecture_faculty_id: 12, lab_consecutive_override: 1 })));
  });

  it('does not let an earlier section response replace the newly selected curriculum', async () => {
    const row = { id: 3, section_id: 8, section_name: 'II AIML-B', subject_id: 21, subject_code: 'CS101', subject_name: 'Current section course', lecture_slots_needed: 3, tutorial_slots_needed: 0, lab_slots_needed: 0, lecture_faculty_id: 12, tutorial_faculty_id: null, lab_lead_faculty_id: null, lab_co_faculty_ids: [], total_slots: 3 };
    let completeOld: ((result: { data: typeof row[] }) => void) | undefined;
    getSectionSubjectAssignments.mockImplementation((params?: { section_id?: number }) => {
      if (params?.section_id === 7) return new Promise((resolve) => { completeOld = resolve; });
      return Promise.resolve({ data: params?.section_id === 8 ? [row] : [] });
    });
    render(<SectionSubjectAssignmentManager sectionList={sections} facultyList={faculty} subjectList={subjects} />);
    await waitFor(() => expect(getSectionSubjectAssignments).toHaveBeenCalledWith({ section_id: 7 }));
    fireEvent.change(screen.getByRole('combobox', { name: 'Student section' }), { target: { value: '8' } });
    expect(await screen.findByText('Current section course')).toBeInTheDocument();
    await act(async () => completeOld?.({ data: [{ ...row, section_id: 7, subject_name: 'Stale section course' }] }));
    expect(screen.queryByText('Stale section course')).not.toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Student section' })).toHaveValue('8');
  });

  it('offers technical ceiling when no programme policy is configured and honours scoped max_block_size when configured', async () => {
    const row = {
      id: 2,
      section_id: 7,
      section_name: 'II AIML-A',
      subject_id: 21,
      subject_code: 'CS101',
      subject_name: 'Foundations of Computing',
      lecture_faculty_id: null,
      tutorial_faculty_id: null,
      lab_lead_faculty_id: 12,
      lab_co_faculty_ids: [],
      lecture_slots_needed: 0,
      tutorial_slots_needed: 0,
      lab_slots_needed: 2,
      lab_consecutive_override: 2,
      total_slots: 2,
    };
    getSectionSubjectAssignments.mockResolvedValue({ data: [row] });

    const { unmount } = render(<SectionSubjectAssignmentManager sectionList={sections} facultyList={faculty} subjectList={subjects} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Edit CS101 assignment' }));
    const override = screen.getByLabelText('CS101 consecutive lab periods');
    expect(Array.from((override as HTMLSelectElement).options).map((option) => option.value)).toEqual(['', '1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11', '12']);
    unmount();

    getSectionEffectiveConfig.mockResolvedValue({ data: { practical_policy: { configured: true, max_block_size: 4 } } });
    const scopedSections = sections.map((s) => ({ ...s, institution_id: 1 }));
    render(<SectionSubjectAssignmentManager sectionList={scopedSections as never} facultyList={faculty} subjectList={subjects} />);
    await waitFor(() => expect(getSectionEffectiveConfig).toHaveBeenCalledWith(1, 7));
    fireEvent.click(await screen.findByRole('button', { name: 'Edit CS101 assignment' }));
    const scopedOverride = screen.getByLabelText('CS101 consecutive lab periods');
    await waitFor(() => expect(Array.from((scopedOverride as HTMLSelectElement).options).map((option) => option.value)).toEqual(['', '1', '2', '3', '4']));
  });
});
