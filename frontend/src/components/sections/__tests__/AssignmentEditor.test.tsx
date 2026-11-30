import React from 'react';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { AssignmentEditor } from '../AssignmentEditor';
import type { AssignmentEditorDraft } from '../AssignmentEditor';
import type { Faculty } from '@/lib/types';

describe('AssignmentEditor reference selectors', () => {
  it('filters faculty options and preserves a selection outside the current search', () => {
    const faculty: Faculty[] = Array.from({ length: 163 }, (_, index) => ({ id: index + 1, name: `Faculty ${index + 1}`, designation: 'Professor' }));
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
    render(<AssignmentEditor assignment={null} selectedCourseId={1} courses={[]} faculty={faculty} draft={draft} sectionName="II AIML-A" storedTotal={1} weeklyQuota={36} busy={false} error={null} onChange={onChange} onCourseChange={vi.fn()} onClose={vi.fn()} onSubmit={vi.fn()} onRemove={vi.fn()} />);
    const search = screen.getByRole('searchbox', { name: 'Search Lecture faculty for new course' });
    const select = screen.getByRole('combobox', { name: 'Lecture faculty for new course' });
    fireEvent.change(search, { target: { value: 'Faculty 163' } });
    expect(within(select).getByRole('option', { name: 'Faculty 163' })).toBeInTheDocument();
    expect(within(select).queryByRole('option', { name: 'Faculty 162' })).not.toBeInTheDocument();
    fireEvent.change(select, { target: { value: '163' } });
    expect(onChange).toHaveBeenCalledWith({ lecture_faculty_id: 163 });
  });
});
