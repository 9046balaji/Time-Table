import React, { useState } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { confirmMasterDeletion } = vi.hoisted(() => ({ confirmMasterDeletion: vi.fn() }));
vi.mock('@/lib/master-delete-review', () => ({ confirmMasterDeletion }));
vi.mock('../CurriculumDetailModal', () => ({ CurriculumDetailModal: () => null }));
vi.mock('../CurriculumEditModal', () => ({ CurriculumEditModal: () => null }));

import { CurriculumMasterProfile } from '../CurriculumMasterProfile';

const makeCourse = (id: number) => ({
  id,
  code: `CS${String(id).padStart(3, '0')}`,
  full_name: `Course ${id}`,
  lecture_hours: 3,
  tutorial_hours: 0,
  lab_hours: 0,
  slot_type: 'L',
  is_lab: false,
  gpu_required: false,
  requires_consecutive: 1,
});

function DeletableCurriculum() {
  const [courses, setCourses] = useState(Array.from({ length: 13 }, (_, index) => makeCourse(index + 1)));
  return <CurriculumMasterProfile
    subjectList={courses}
    onDeleteSubject={async (id) => setCourses((items) => items.filter((course) => course.id !== id))}
  />;
}

describe('CurriculumMasterProfile', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    confirmMasterDeletion.mockResolvedValue(true);
  });

  it('clamps pagination when deleting the only course on the last page', async () => {
    render(<DeletableCurriculum />);
    const pageStatus = (expected: string) => screen.getByText((_, element) => element?.tagName === 'SPAN' && element.textContent?.replace(/\s+/g, ' ').trim() === expected);
    expect(pageStatus('Showing 1 to 12 of 13 curriculum courses')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Next/ }));
    expect(pageStatus('Showing 13 to 13 of 13 curriculum courses')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Delete course CS013' }));

    await waitFor(() => expect(screen.getByText('Course 1')).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /Next/ })).not.toBeInTheDocument();
    expect(screen.getByText('Course 12')).toBeInTheDocument();
  });

  it('keeps tutorial-only courses out of the Theory Lectures filter', () => {
    render(<CurriculumMasterProfile subjectList={[
      { ...makeCourse(1), code: 'LEC101', full_name: 'Lecture Foundations' },
      { ...makeCourse(2), code: 'TUT101', full_name: 'Tutorial Practice', slot_type: 'T', lecture_hours: 0, tutorial_hours: 1 },
    ]} />);

    fireEvent.click(screen.getByRole('button', { name: 'Theory Lectures' }));

    expect(screen.getByText('Lecture Foundations')).toBeInTheDocument();
    expect(screen.queryByText('Tutorial Practice')).not.toBeInTheDocument();
  });

  it('labels tutorial-only courses as Tutorial in both table and card views', () => {
    render(<CurriculumMasterProfile subjectList={[{
      ...makeCourse(1), code: 'TUT101', full_name: 'Tutorial Practice',
      slot_type: 'T', lecture_hours: 0, tutorial_hours: 1,
    }]} />);

    expect(screen.getByText('Tutorial')).toBeInTheDocument();
    expect(screen.queryByText('Lecture')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Show courses as cards' }));
    expect(screen.getByText('Tutorial')).toBeInTheDocument();
    expect(screen.queryByText('Lecture Subject')).not.toBeInTheDocument();
  });

  it('defaults to course cards on narrow screens and respects an explicit view choice', () => {
    const originalWidth = window.innerWidth;
    window.innerWidth = 390;

    try {
      render(<CurriculumMasterProfile subjectList={[makeCourse(1)]} />);

      expect(screen.getByRole('button', { name: 'Show courses as cards' })).toHaveAttribute('aria-pressed', 'true');
      expect(screen.getByRole('button', { name: 'Inspect course CS001: Course 1' })).toBeInTheDocument();
      expect(screen.queryByRole('table')).not.toBeInTheDocument();

      fireEvent.click(screen.getByRole('button', { name: 'Show courses as a table' }));
      expect(screen.getByRole('table')).toBeInTheDocument();

      window.innerWidth = 1280;
      fireEvent.resize(window);
      expect(screen.getByRole('table')).toBeInTheDocument();
    } finally {
      window.innerWidth = originalWidth;
    }
  });
});
