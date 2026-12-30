import React, { useState } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { confirmMasterDeletion, getSectionTimetable } = vi.hoisted(() => ({
  confirmMasterDeletion: vi.fn(),
  getSectionTimetable: vi.fn(),
}));

vi.mock('@/lib/master-delete-review', () => ({ confirmMasterDeletion }));
vi.mock('@/lib/api', () => ({ timetableApi: { getSectionTimetable } }));

import { SectionMasterProfile } from '../SectionMasterProfile';

const makeSection = (index: number) => ({
  id: index,
  name: `Section ${String(index).padStart(2, '0')}`,
  year_level: 2,
  strength: 60,
  is_active: true,
});

function DeletableSections() {
  const [sections, setSections] = useState(Array.from({ length: 13 }, (_, index) => makeSection(index + 1)));
  return (
    <SectionMasterProfile
      sectionList={sections}
      onDeleteSection={async (id) => setSections((items) => items.filter((section) => section.id !== id))}
    />
  );
}

describe('SectionMasterProfile pagination', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    confirmMasterDeletion.mockResolvedValue(true);
    getSectionTimetable.mockResolvedValue({ data: [] });
  });

  it('clamps pagination after deleting the only cohort on the last page', async () => {
    render(<DeletableSections />);
    const pageStatus = (expected: string) => screen.getByText((_, element) =>
      element?.tagName === 'SPAN' && element.textContent?.replace(/\s+/g, ' ').trim() === expected,
    );

    expect(pageStatus('Showing 1 to 12 of 13 section cohorts')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Next/ }));
    expect(pageStatus('Showing 13 to 13 of 13 section cohorts')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Delete section Section 13' }));

    await waitFor(() => expect(screen.getByText('Section 12')).toBeInTheDocument());
    expect(screen.queryByText('Section 13')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Next/ })).not.toBeInTheDocument();
    expect(screen.getByText('Section 12')).toBeInTheDocument();
  });

  it('filters by arbitrary explicit year metadata and leaves missing metadata unclassified', () => {
    render(
      <SectionMasterProfile
        sectionList={[
          { id: 70, name: 'Year Eight Cohort', year_level: 8, strength: 30, is_active: true },
          { id: 71, name: 'II Name Does Not Establish Year', strength: 30, is_active: true },
        ]}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Year 8 (1)' }));
    expect(screen.getByText('Year Eight Cohort')).toBeInTheDocument();
    expect(screen.queryByText('II Name Does Not Establish Year')).not.toBeInTheDocument();
  });
});
