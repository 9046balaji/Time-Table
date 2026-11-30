import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { getSectionTimetable } = vi.hoisted(() => ({ getSectionTimetable: vi.fn() }));
vi.mock('@/lib/api', () => ({ timetableApi: { getSectionTimetable } }));

import { SectionMasterProfile } from '../SectionMasterProfile';
import { CurriculumMasterProfile } from '@/components/subjects/CurriculumMasterProfile';

describe('Master data cards', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getSectionTimetable.mockResolvedValue({ data: [] });
  });

  it('opens the course dossier from the keyboard', async () => {
    render(<CurriculumMasterProfile subjectList={[{ id: 1, code: 'CS101', full_name: 'Foundations of Computing', lecture_hours: 3, tutorial_hours: 0, lab_hours: 0, is_lab: false, gpu_required: false, slot_type: 'L' }]} />);
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show courses as a table' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', { name: 'Show courses as cards' }));
    const card = screen.getByRole('button', { name: 'Inspect course CS101: Foundations of Computing' });
    card.focus();
    fireEvent.keyDown(card, { key: 'Enter' });
    expect(await screen.findByRole('dialog', { name: 'Foundations of Computing' })).toBeInTheDocument();
  });

  it('opens section timetable details from the keyboard', async () => {
    render(<SectionMasterProfile sectionList={[{ id: 7, name: 'II AIML-A', year_level: 2, strength: 60, is_active: true }]} />);
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show sections as a table' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', { name: 'Show sections as cards' }));
    const card = screen.getByRole('button', { name: 'View timetable details for section II AIML-A' });
    card.focus();
    fireEvent.keyDown(card, { key: ' ' });
    expect(await screen.findByRole('dialog', { name: 'II AIML-A Master Dossier' })).toBeInTheDocument();
  });

  it('opens a section dossier when reached from a readiness target link', async () => {
    render(<SectionMasterProfile sectionList={[{ id: 7, name: 'II AIML-A', year_level: 2, strength: 60, is_active: true }]} initialSectionId={7} />);
    expect(await screen.findByRole('dialog', { name: 'II AIML-A Master Dossier' })).toBeInTheDocument();
  });

  it('keeps sections with unknown year data out of academic year buckets', () => {
    render(<SectionMasterProfile sectionList={[{ id: 17, name: 'AIML Cohort X', strength: 0, is_active: true }]} />);
    expect(screen.getByRole('button', { name: 'All (1)' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', { name: 'Not classified (1)' }));
    expect(screen.getByText('Year not recorded')).toBeInTheDocument();
    expect(screen.getByText('0 Students')).toBeInTheDocument();
    expect(screen.getByText('No year-specific rule shown')).toBeInTheDocument();
  });
});
