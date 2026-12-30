import React from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { AssignmentEditor } from '../AssignmentEditor';
import type { AssignmentEditorDraft } from '../AssignmentEditor';
import type { Faculty } from '@/lib/types';

describe('AssignmentEditor reference selectors', () => {
  const faculty: Faculty[] = Array.from({ length: 163 }, (_, index) => ({ id: index + 1, name: `Faculty ${index + 1}`, designation: 'Professor' }));

  it('moves focus to save errors and marks that focused alert visibly', async () => {
    const draft: AssignmentEditorDraft = {
      lecture_slots_needed: 1,
      tutorial_slots_needed: 0,
      lab_slots_needed: 0,
      lecture_faculty_id: null,
      tutorial_faculty_id: null,
      lab_lead_faculty_id: null,
      lab_co_faculty_ids: [],
      lab_consecutive_override: null,
    };
    render(<AssignmentEditor assignment={null} selectedCourseId={1} courses={[]} faculty={faculty} draft={draft} sectionName="II AIML-A" storedTotal={1} busy={false} error="The assignment could not be saved." onChange={vi.fn()} onCourseChange={vi.fn()} onClose={vi.fn()} onSubmit={vi.fn()} onRemove={vi.fn()} />);

    const alert = await screen.findByRole('alert');
    await waitFor(() => expect(alert).toHaveFocus());
    expect(alert).toHaveClass('ca-editor-error');
  });

  it('filters faculty options and preserves a selection outside the current search', () => {
    const draft: AssignmentEditorDraft = {
      lecture_slots_needed: 1,
      tutorial_slots_needed: 0,
      lab_slots_needed: 0,
      lecture_faculty_id: null,
      tutorial_faculty_id: null,
      lab_lead_faculty_id: null,
      lab_co_faculty_ids: [],
      lab_consecutive_override: null,
    };
    const onChange = vi.fn();
    render(<AssignmentEditor assignment={null} selectedCourseId={1} courses={[]} faculty={faculty} draft={draft} sectionName="II AIML-A" storedTotal={1} busy={false} error={null} onChange={onChange} onCourseChange={vi.fn()} onClose={vi.fn()} onSubmit={vi.fn()} onRemove={vi.fn()} />);
    const search = screen.getByRole('searchbox', { name: 'Search Lecture faculty for new course' });
    const select = screen.getByRole('combobox', { name: 'Lecture faculty for new course' });
    fireEvent.change(search, { target: { value: 'Faculty 163' } });
    expect(within(select).getByRole('option', { name: 'Faculty 163' })).toBeInTheDocument();
    expect(within(select).queryByRole('option', { name: 'Faculty 162' })).not.toBeInTheDocument();
    fireEvent.change(select, { target: { value: '163' } });
    expect(onChange).toHaveBeenCalledWith({ lecture_faculty_id: 163 });
  });

  it('hides instructor pickers for zero-demand components without an existing link', () => {
    const draft: AssignmentEditorDraft = {
      lecture_slots_needed: 1,
      tutorial_slots_needed: 0,
      lab_slots_needed: 0,
      lecture_faculty_id: null,
      tutorial_faculty_id: null,
      lab_lead_faculty_id: null,
      lab_co_faculty_ids: [],
      lab_consecutive_override: null,
    };

    render(<AssignmentEditor assignment={null} selectedCourseId={1} courses={[]} faculty={faculty} draft={draft} sectionName="II AIML-A" storedTotal={1} busy={false} error={null} onChange={vi.fn()} onCourseChange={vi.fn()} onClose={vi.fn()} onSubmit={vi.fn()} onRemove={vi.fn()} />);

    expect(screen.getByRole('searchbox', { name: 'Search Lecture faculty for new course' })).toBeInTheDocument();
    expect(screen.queryByRole('searchbox', { name: 'Search Tutorial faculty for new course' })).not.toBeInTheDocument();
    expect(screen.queryByRole('searchbox', { name: 'Search Lab lead for new course' })).not.toBeInTheDocument();
    expect(screen.getAllByText('No weekly demand. Add slots to choose an instructor.')).toHaveLength(2);
  });

  it('keeps a zero-demand instructor link editable so legacy data can be cleared', () => {
    const draft: AssignmentEditorDraft = {
      lecture_slots_needed: 1,
      tutorial_slots_needed: 0,
      lab_slots_needed: 0,
      lecture_faculty_id: null,
      tutorial_faculty_id: 163,
      lab_lead_faculty_id: null,
      lab_co_faculty_ids: [],
      lab_consecutive_override: null,
    };

    render(<AssignmentEditor assignment={null} selectedCourseId={1} courses={[]} faculty={faculty} draft={draft} sectionName="II AIML-A" storedTotal={1} busy={false} error={null} onChange={vi.fn()} onCourseChange={vi.fn()} onClose={vi.fn()} onSubmit={vi.fn()} onRemove={vi.fn()} />);

    const tutorialSelect = screen.getByRole('combobox', { name: 'Tutorial faculty for new course' });
    expect(tutorialSelect).toHaveValue('163');
    expect(screen.getByText('No weekly demand is recorded. The existing instructor link remains editable so it can be cleared.')).toBeInTheDocument();
  });

  it('renders practical consecutive period options up to the configured programme limit', () => {
    const draft: AssignmentEditorDraft = {
      lecture_slots_needed: 0,
      tutorial_slots_needed: 0,
      lab_slots_needed: 6,
      lecture_faculty_id: null,
      tutorial_faculty_id: null,
      lab_lead_faculty_id: null,
      lab_co_faculty_ids: [],
      lab_consecutive_override: 5,
    };
    const onChange = vi.fn();
    render(
      <AssignmentEditor
        assignment={null}
        selectedCourseId={1}
        courses={[]}
        faculty={faculty}
        draft={draft}
        sectionName="I STUDIO-A"
        storedTotal={6}
        maxLabConsecutive={6}
        busy={false}
        error={null}
        onChange={onChange}
        onCourseChange={vi.fn()}
        onClose={vi.fn()}
        onSubmit={vi.fn()}
        onRemove={vi.fn()}
      />,
    );

    const select = screen.getByLabelText('Consecutive lab periods for new course');
    expect(select).toHaveValue('5');
    expect(within(select).getByRole('option', { name: '6 periods' })).toBeInTheDocument();
    expect(within(select).queryByRole('option', { name: '7 periods' })).not.toBeInTheDocument();
    expect(screen.getByText(/Approved programme limit: up to 6 consecutive periods/)).toBeInTheDocument();
  });
});
