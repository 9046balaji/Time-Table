import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { getMasterReadiness } = vi.hoisted(() => ({ getMasterReadiness: vi.fn() }));
vi.mock('@/lib/api', () => ({ timetableApi: { getMasterReadiness } }));

import { MasterDataReadiness } from '../MasterDataReadiness';

const issues = [
  ...Array.from({ length: 10 }, (_, index) => ({ code: 'OVER_QUOTA', message: `Section ${index + 1} exceeds its weekly quota.`, tab: 'assignments', entity_id: index + 1, severity: 'error' })),
  { code: 'ANCHOR_VENUE', message: 'Section 11 has an undersized anchor venue.', tab: 'sections', entity_id: 11, severity: 'warning' },
  { code: 'COHORT_VENUE', message: 'COMB_01 needs a larger venue.', tab: 'institution', entity_id: 12, severity: 'error' },
  { code: 'MISSING_PROTECTION', message: 'Year 4 Tuesday P1 protection is missing.', tab: 'institution', entity_id: null, severity: 'error' },
];

describe('MasterDataReadiness', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getMasterReadiness.mockResolvedValue({ data: { counts: { sections: 44, courses: 108, faculty: 163, venues: 45, assignments: 424 }, issues } });
  });

  it('groups issues and bounds the list with paging', async () => {
    render(<MasterDataReadiness />);
    fireEvent.click(screen.getByRole('button', { name: 'Check master data' }));
    expect(await screen.findByText('13 of 13 issues shown · 12 need attention')).toBeInTheDocument();
    expect(screen.getAllByText('Curriculum & assignments').length).toBeGreaterThan(0);
    expect(screen.getByRole('navigation', { name: 'Readiness issue pages' })).toHaveTextContent('1 / 2');
    expect(screen.getByText('Showing 1–10 of 13')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(screen.getByText('Showing 11–13 of 13')).toBeInTheDocument();
    expect(screen.getByText('COMB_01 needs a larger venue.')).toBeInTheDocument();
  });

  it('filters issues by category, severity and search while keeping the correct deep link', async () => {
    render(<MasterDataReadiness />);
    fireEvent.click(screen.getByRole('button', { name: 'Check master data' }));
    await screen.findByText('13 of 13 issues shown · 12 need attention');
    fireEvent.change(screen.getByRole('combobox', { name: 'Filter by category' }), { target: { value: 'Combined cohorts' } });
    expect(await screen.findByText('COMB_01 needs a larger venue.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Review record' })).toHaveAttribute('href', '/configure?tab=institution');
    expect(screen.queryByText('Section 1 exceeds its weekly quota.')).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search readiness issues' }), { target: { value: 'not-a-match' } });
    expect(screen.getByText('No issues match these filters. Change the search or filters to see more.')).toBeInTheDocument();
  });

  it('shows retry feedback on failure and a clear empty result after retry', async () => {
    getMasterReadiness.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({ data: { counts: {}, issues: [] } });
    render(<MasterDataReadiness />);
    fireEvent.click(screen.getByRole('button', { name: 'Check master data' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('The checks could not be loaded.');
    fireEvent.click(screen.getByRole('button', { name: 'Retry checks' }));
    await waitFor(() => expect(screen.getByText(/No issues found by these checks/)).toBeInTheDocument());
  });

  it('uses verified target IDs and keeps source evidence optional and expandable', async () => {
    getMasterReadiness.mockResolvedValueOnce({ data: { counts: {}, issues: [{
      code: 'MISSING_FACULTY', message: 'Assignment needs a faculty reference.', tab: 'assignments', entity_id: 812, severity: 'error',
      entity_type: 'assignment', target: { tab: 'assignments', entity_type: 'assignment', entity_id: 812, section_id: 9, course_id: 37 },
      current_values: { lecture_faculty_id: null }, expected_values: { lecture_faculty_id: 'Assigned faculty record' },
      source_evidence: { source: 'persisted_master_data', rule_code: 'FACULTY_REFERENCE' }, decision_status: 'ACTION_REQUIRED',
    }] } });
    render(<MasterDataReadiness />);
    fireEvent.click(screen.getByRole('button', { name: 'Check master data' }));
    expect(await screen.findByRole('link', { name: 'Review record' })).toHaveAttribute('href', '/configure?tab=assignments&section_id=9&course_id=37');
    fireEvent.click(screen.getByText('Issue details and evidence'));
    expect(screen.getByText('Expected values')).toBeInTheDocument();
    expect(screen.getByText(/FACULTY_REFERENCE/)).toBeInTheDocument();
  });
});
