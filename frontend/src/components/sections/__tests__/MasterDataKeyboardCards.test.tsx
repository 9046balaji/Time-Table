import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { getSectionTimetable, getVersionCalendar } = vi.hoisted(() => ({ getSectionTimetable: vi.fn(), getVersionCalendar: vi.fn() }));
vi.mock('@/lib/api', () => ({ timetableApi: { getSectionTimetable, getVersionCalendar } }));

import { SectionMasterProfile } from '../SectionMasterProfile';
import { CurriculumMasterProfile } from '@/components/subjects/CurriculumMasterProfile';

describe('Master data cards', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getSectionTimetable.mockResolvedValue({ data: [] });
    getVersionCalendar.mockResolvedValue({ data: { status: 'UNAVAILABLE_LEGACY', academic_year_id: 4, snapshot: null } });
  });

  it('opens the course dossier from the keyboard', async () => {
    render(<CurriculumMasterProfile subjectList={[{ id: 1, code: 'CS101', full_name: 'Foundations of Computing', lecture_hours: 3, tutorial_hours: 0, lab_hours: 0, is_lab: false, gpu_required: false, slot_type: 'L' }]} />);
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show courses as a table' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', { name: 'Show courses as cards' }));
    const card = screen.getByRole('button', { name: 'Inspect course CS101: Foundations of Computing' });
    card.focus();
    fireEvent.keyDown(card, { key: 'Enter' });
    const dialog = await screen.findByRole('dialog', { name: 'Foundations of Computing' });
    expect(dialog).toHaveClass('motion-reduce:animate-none');
    expect(dialog.parentElement).toHaveClass('motion-reduce:animate-none');
    const activeTab = screen.getByRole('tab', { name: /Curriculum Structure & Credits/ });
    expect(activeTab).toHaveAttribute('tabindex', '0');
    fireEvent.keyDown(activeTab, { key: 'ArrowRight' });
    const solverTab = screen.getByRole('tab', { name: /Solver Rules & Consecutiveness/ });
    expect(solverTab).toHaveFocus();
    expect(solverTab).toHaveAttribute('aria-selected', 'true');
    expect(solverTab).toHaveAttribute('aria-controls', 'curriculum-dossier-panel-solver');
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', solverTab.id);
  });

  it('opens section timetable details from the keyboard', async () => {
    render(<SectionMasterProfile sectionList={[{ id: 7, name: 'II AIML-A', year_level: 2, strength: 60, is_active: true }]} />);
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show sections as a table' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', { name: 'Show sections as cards' }));
    const card = screen.getByRole('button', { name: 'View timetable details for section II AIML-A' });
    card.focus();
    fireEvent.keyDown(card, { key: ' ' });
    const dialog = await screen.findByRole('dialog', { name: 'II AIML-A' });
    expect(dialog).toHaveClass('motion-reduce:animate-none');
    expect(dialog.parentElement).toHaveClass('motion-reduce:animate-none');
    const activeTab = screen.getByRole('tab', { name: /Timetable/ });
    fireEvent.keyDown(activeTab, { key: 'ArrowRight' });
    const quotaTab = screen.getByRole('tab', { name: 'Quota policy' });
    expect(quotaTab).toHaveFocus();
    expect(quotaTab).toHaveAttribute('aria-selected', 'true');
    expect(quotaTab).toHaveAttribute('aria-controls', 'section-dossier-panel-quotas');
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', quotaTab.id);
    expect(screen.getByRole('tablist')).toHaveClass('flex-wrap');
    fireEvent.click(screen.getByRole('tab', { name: /Timetable/ }));
    expect(screen.getByText(/no verified calendar snapshot/)).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: /Verified timetable calendar/ })).not.toBeInTheDocument();
  });

  it('opens a section dossier when reached from a readiness target link', async () => {
    render(<SectionMasterProfile sectionList={[{ id: 7, name: 'II AIML-A', year_level: 2, strength: 60, is_active: true }]} initialSectionId={7} />);
    expect(await screen.findByRole('dialog', { name: 'II AIML-A' })).toBeInTheDocument();
    await waitFor(() => expect(getSectionTimetable).toHaveBeenCalledWith('7', undefined));
  });

  it('shows the recorded program label instead of a fixed B.Tech ACSE label', async () => {
    render(<SectionMasterProfile sectionList={[{
      id: 7, name: 'II AIML-A', branch: 'AIML', year_level: 2, strength: 60, is_active: true,
    }]} initialSectionId={7} />);

    const dialog = await screen.findByRole('dialog', { name: 'II AIML-A' });
    expect(dialog).toHaveTextContent('AIML');
    expect(dialog).not.toHaveTextContent('B.Tech ACSE Cohort');
    expect(dialog).not.toHaveTextContent('ACSE Department');
  });

  it('shows only persisted branch identity in the section card', () => {
    render(<SectionMasterProfile sectionList={[{
      id: 98,
      name: 'Cohort North',
      branch_code: 'BIO-X',
      branch_name: 'Biology Systems',
      year_level: 8,
      strength: 42,
      is_active: true,
    }]} />);

    fireEvent.click(screen.getByRole('button', { name: 'Show sections as cards' }));
    expect(screen.getByRole('button', { name: 'View timetable details for section Cohort North' })).toHaveTextContent('BIO-X');
    expect(screen.queryByText('ACSE')).not.toBeInTheDocument();
  });

  it('does not keep the previous section timetable visible while the next one loads', async () => {
    let resolveSecond: ((value: { data: Record<string, unknown>[] }) => void) | undefined;
    getSectionTimetable
      .mockResolvedValueOnce({ data: [{ day: 'MON', period: 1, subject: 'First section course' }] })
      .mockImplementationOnce(() => new Promise((resolve) => { resolveSecond = resolve; }));

    render(<SectionMasterProfile sectionList={[
      { id: 7, name: 'II AIML-A', year_level: 2, strength: 60, is_active: true },
      { id: 8, name: 'II DS-A', year_level: 2, strength: 60, is_active: true },
    ]} initialSectionId={7} />);

    await screen.findByRole('button', { name: /First section course/ });
    fireEvent.click(screen.getByRole('button', { name: 'Next section' }));

    const dialog = await screen.findByRole('dialog', { name: 'II DS-A' });
    expect(screen.getByRole('status')).toHaveTextContent('Loading timetable');
    expect(screen.queryByRole('button', { name: /First section course/ })).not.toBeInTheDocument();

    resolveSecond?.({ data: [{ day: 'TUE', period: 2, subject: 'Second section course' }] });
    await screen.findByRole('button', { name: /Second section course/ });
    expect(dialog).toBeInTheDocument();
  });

  it('does not claim class-free periods when timetable data failed to load', async () => {
    getSectionTimetable.mockRejectedValueOnce(new Error('Timetable unavailable'));
    render(<SectionMasterProfile sectionList={[{ id: 7, name: 'II AIML-A', year_level: 2, strength: 60, is_active: true }]} initialSectionId={7} />);

    expect(await screen.findByText('Timetable unavailable')).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Weekly timetable, scroll horizontally' })).not.toBeInTheDocument();
    expect(screen.queryByText(/Free Study \/ Recess Period|P\d+ Free/)).not.toBeInTheDocument();
  });

  it('uses the selected version’s verified calendar only when its academic year matches the section', async () => {
    getVersionCalendar.mockResolvedValueOnce({ data: {
      status: 'VERIFIED', academic_year_id: 4, snapshot: {
        schema_version: 2,
        shift_calendars: { DAY: {
          teaching_slots: [{ id: 101, shift_id: 'DAY', day: 'MON', period: 1, start_time: '08:30:00', end_time: '09:20:00' }],
          blocked_intervals: [],
        } },
      },
    } });
    getSectionTimetable.mockResolvedValueOnce({ data: [{ id: 1, time_slot_id: 101, day: 'MON', period: 1, subject: 'CS101' }] });
    render(<SectionMasterProfile
      sectionList={[{ id: 7, name: 'II AIML-A', year_level: 2, academic_year_id: 4, strength: 60, is_active: true }]}
      initialSectionId={7}
      activeVersionId={260}
    />);

    expect(await screen.findByRole('region', { name: 'Verified timetable calendar, scroll horizontally' })).toHaveTextContent('MON');
    expect(getVersionCalendar).toHaveBeenCalledWith(260);
  });

  it('withholds a verified calendar when its academic year differs from the section', async () => {
    getVersionCalendar.mockResolvedValueOnce({ data: {
      status: 'VERIFIED', academic_year_id: 5, snapshot: {
        schema_version: 2,
        shift_calendars: { DAY: {
          teaching_slots: [{ id: 101, shift_id: 'DAY', day: 'MON', period: 1, start_time: '08:30:00', end_time: '09:20:00' }],
          blocked_intervals: [],
        } },
      },
    } });
    render(<SectionMasterProfile
      sectionList={[{ id: 7, name: 'II AIML-A', year_level: 2, academic_year_id: 4, strength: 60, is_active: true }]}
      initialSectionId={7}
      activeVersionId={260}
    />);

    expect(await screen.findByText(/calendar did not pass verification/)).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: /Verified timetable calendar/ })).not.toBeInTheDocument();
  });

  it('does not show attendance as a clash result or invent missing venue and faculty data', async () => {
    getSectionTimetable.mockResolvedValueOnce({ data: [{ day: 'MON', period: 1, subject: 'CS101' }] });
    render(<SectionMasterProfile sectionList={[{ id: 7, name: 'II AIML-A', year_level: 2, strength: 60, is_active: true }]} initialSectionId={7} />);

    const slot = await screen.findByRole('button', { name: /CS101/ });
    fireEvent.click(slot);

    expect(screen.queryByText('Student Attendance')).not.toBeInTheDocument();
    expect(screen.queryByText('Zero Clash Passed')).not.toBeInTheDocument();
    expect(screen.getByText('Venue')).toBeInTheDocument();
    expect(screen.getByText('Course Instructor')).toBeInTheDocument();
    expect(screen.getAllByText('Not recorded').length).toBeGreaterThan(0);
  });

  it('keeps sections with unknown year data out of academic year buckets', () => {
    render(<SectionMasterProfile sectionList={[{ id: 17, name: 'AIML Cohort X', strength: 0, is_active: true }]} />);
    expect(screen.getByRole('button', { name: 'All (1)' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', { name: 'Year level missing (1)' }));
    fireEvent.click(screen.getByRole('button', { name: 'Show sections as cards' }));
    expect(screen.getByRole('button', { name: 'View timetable details for section AIML Cohort X' })).toHaveTextContent('Year n/a');
    expect(screen.getByText('0 students')).toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Policy status' })).not.toBeInTheDocument();
  });

  it('shows recorded zero strength and missing year honestly in the section dossier', async () => {
    render(<SectionMasterProfile sectionList={[{ id: 18, name: 'AIML Cohort X', strength: 0, is_active: true }]} initialSectionId={18} />);
    const dialog = await screen.findByRole('dialog', { name: 'AIML Cohort X' });
    expect(dialog).toHaveTextContent('0 students');
    expect(dialog).toHaveTextContent('0 Students');
    expect(dialog).toHaveTextContent('Year CohortNot recorded');
    expect(dialog).not.toHaveTextContent(/66 students/i);
    expect(dialog).not.toHaveTextContent('Year 2');
  });
});
