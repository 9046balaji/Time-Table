import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { FacultyCompetencyEditor } from '../FacultyCompetencyEditor';
import { facultyCompetencyApi } from '@/lib/facultyCompetencyApi';
import { timetableApi } from '@/lib/api';

vi.mock('@/lib/facultyCompetencyApi', () => ({
  facultyCompetencyApi: {
    list: vi.fn(),
    patch: vi.fn(),
    remove: vi.fn(),
  },
}));

const subject = {
  id: 44,
  code: 'CS440',
  full_name: 'Reliable Systems',
  lecture_hours: 3,
  tutorial_hours: 1,
  lab_hours: 2,
  is_lab: true,
  gpu_required: false,
  slot_type: 'PRACTICAL',
};

afterEach(() => vi.restoreAllMocks());
beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(timetableApi, 'getSubjects').mockResolvedValue({ data: [subject] } as never);
  vi.mocked(facultyCompetencyApi.list).mockResolvedValue({
    faculty_id: 12,
    items: [{ subject_id: 44, component: 'T', rating: 0.7 }],
  });
  vi.mocked(facultyCompetencyApi.patch).mockResolvedValue({ faculty_id: 12, items: [] });
  vi.mocked(facultyCompetencyApi.remove).mockResolvedValue(undefined);
});

describe('FacultyCompetencyEditor', () => {
  it('loads persisted component ratings and keeps missing ratings visibly unknown', async () => {
    render(<FacultyCompetencyEditor facultyId={12} />);

    expect(await screen.findByRole('heading', { name: 'Subject component competency' })).toBeInTheDocument();
    expect(screen.getByLabelText('CS440 Lecture competency')).toHaveValue('');
    expect(screen.getByLabelText('CS440 Tutorial competency')).toHaveValue('0.7');
    expect(screen.getByLabelText('CS440 Practical / Lab competency')).toHaveValue('');
    expect(screen.getByText(/not treated as a 0 rating/i)).toBeInTheDocument();
    expect(facultyCompetencyApi.patch).not.toHaveBeenCalled();
  });

  it('saves only the edited rating and retains missing components as unknown', async () => {
    render(<FacultyCompetencyEditor facultyId={12} />);
    const lecture = await screen.findByLabelText('CS440 Lecture competency');
    expect(lecture).toHaveValue('');
    fireEvent.change(lecture, { target: { value: '1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save competency ratings' }));

    await waitFor(() => expect(facultyCompetencyApi.patch).toHaveBeenCalledWith(12, [
      { subject_id: 44, component: 'L', rating: 1 },
    ]));
    expect(facultyCompetencyApi.remove).not.toHaveBeenCalled();
  });

  it('deletes a saved rating when it is explicitly reset to unknown', async () => {
    render(<FacultyCompetencyEditor facultyId={12} />);
    const tutorial = await screen.findByLabelText('CS440 Tutorial competency');
    fireEvent.change(tutorial, { target: { value: '' } });
    await waitFor(() => expect(screen.getByRole('button', { name: 'Save competency ratings' })).toBeEnabled());
    fireEvent.click(screen.getByRole('button', { name: 'Save competency ratings' }));

    await waitFor(() => expect(facultyCompetencyApi.remove).toHaveBeenCalledWith(12, 44, 'T'));
    expect(facultyCompetencyApi.patch).not.toHaveBeenCalled();
  });
});
