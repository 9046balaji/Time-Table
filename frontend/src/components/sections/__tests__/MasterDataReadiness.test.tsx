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
    window.localStorage.clear();
    getMasterReadiness.mockResolvedValue({ data: { counts: { sections: 44, courses: 108, faculty: 163, venues: 45, assignments: 424 }, issues } });
  });

  it('groups issues and bounds the list with paging', async () => {
    render(<MasterDataReadiness />);
    await screen.findByRole('combobox', { name: 'Filter by severity' });
    fireEvent.change(screen.getByRole('combobox', { name: 'Filter by severity' }), { target: { value: 'all' } });
    expect(await screen.findByText('13 of 13 issues shown · 12 need attention in this view')).toBeInTheDocument();
    expect(screen.getAllByText('Curriculum & assignments').length).toBeGreaterThan(0);
    expect(screen.getByRole('navigation', { name: 'Readiness issue pages' })).toHaveTextContent('1 / 2');
    expect(screen.getByText('Showing review records 1–10 of 13')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(screen.getByText('Showing review records 11–13 of 13')).toBeInTheDocument();
    expect(screen.getByText('Cohort venue capacity needs review')).toBeInTheDocument();
  });

  it('loads checks on entry and refreshes from the visible results view', async () => {
    render(<MasterDataReadiness />);
    expect(await screen.findByText('12 of 13 issues shown · 12 need attention in this view')).toBeInTheDocument();
    expect(getMasterReadiness).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'Refresh checks' }));
    await waitFor(() => expect(getMasterReadiness).toHaveBeenCalledTimes(2));
    expect(getMasterReadiness).toHaveBeenCalledTimes(2);
  });

  it('filters issues by category, severity and search while keeping the correct deep link', async () => {
    render(<MasterDataReadiness />);
    await screen.findByRole('combobox', { name: 'Filter by severity' });
    fireEvent.change(screen.getByRole('combobox', { name: 'Filter by severity' }), { target: { value: 'all' } });
    await screen.findByText('13 of 13 issues shown · 12 need attention in this view');
    fireEvent.click(screen.getByRole('button', { name: /Combined cohorts/ }));
    expect(await screen.findByText('Cohort venue capacity needs review')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Review record' })).toHaveAttribute('href', '/configure?tab=institution');
    expect(screen.queryByText('Section 1 exceeds its weekly quota.')).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search readiness issues' }), { target: { value: 'not-a-match' } });
    expect(screen.getByText(/No issues match these filters/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
    expect(await screen.findByText('13 of 13 issues shown · 12 need attention in this view')).toBeInTheDocument();
  });

  it('searches by linked record IDs as well as issue text', async () => {
    render(<MasterDataReadiness />);
    await screen.findByRole('combobox', { name: 'Filter by severity' });
    fireEvent.change(screen.getByRole('combobox', { name: 'Filter by severity' }), { target: { value: 'all' } });
    await screen.findByText('13 of 13 issues shown · 12 need attention in this view');
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search readiness issues' }), { target: { value: '11' } });
    expect(await screen.findByText('1 of 13 issues shown · 0 need attention in this view')).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText(/Show findings and evidence/));
    expect(screen.getByText(/Section 11 has an undersized anchor venue/)).toBeInTheDocument();
  });

  it('links combined-cohort findings to the specific institution record', async () => {
    getMasterReadiness.mockResolvedValueOnce({ data: { counts: {}, issues: [{
      code: 'COHORT_VENUE', message: 'COMB_26 venue capacity needs review.', tab: 'institution', entity_id: 26, severity: 'error',
      target: { tab: 'institution', entity_type: 'combined_cohort', entity_id: 26 },
    }] } });
    render(<MasterDataReadiness />);
    expect(await screen.findByRole('link', { name: 'Review record' })).toHaveAttribute('href', '/configure?tab=institution&entity_type=combined_cohort&entity_id=26');
  });

  it('classifies catalog findings separately and maps course links to the curriculum editor', async () => {
    getMasterReadiness.mockResolvedValueOnce({ data: { counts: {}, issues: [{
      code: 'DUPLICATE_COURSE_CODE', message: 'Course code CS101 is repeated.', tab: 'courses', entity_id: 41, severity: 'error',
      target: { tab: 'courses', entity_type: 'course', entity_id: 41 },
    }] } });
    render(<MasterDataReadiness />);
    expect(await screen.findByText('Duplicate course code')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Review record' })).toHaveAttribute('href', '/configure?tab=subjects&entity_id=41');
  });

  it('places ambiguous cohort references and duplicate location records in relevant groups', async () => {
    getMasterReadiness.mockResolvedValueOnce({ data: { counts: {}, issues: [
      { code: 'AMBIGUOUS_COHORT_SECTION_REFERENCE', message: 'Cohort section is ambiguous.', tab: 'institution', entity_id: 1, severity: 'error', target: { tab: 'institution', entity_type: 'combined_cohort', entity_id: 1 } },
      { code: 'AMBIGUOUS_COHORT_COURSE_REFERENCE', message: 'Cohort course is ambiguous.', tab: 'institution', entity_id: 1, severity: 'error' },
      { code: 'AMBIGUOUS_COHORT_ROOM_REFERENCE', message: 'Cohort room is ambiguous.', tab: 'institution', entity_id: 1, severity: 'error' },
      { code: 'DUPLICATE_SECTION_NAME', message: 'A section name is repeated.', tab: 'sections', entity_id: 1, severity: 'error' },
      { code: 'DUPLICATE_ROOM_CODE', message: 'A room code is repeated.', tab: 'rooms', entity_id: 1, severity: 'error' },
    ] } });
    render(<MasterDataReadiness />);
    expect(await screen.findByText('5 of 5 issues shown · 5 need attention in this view')).toBeInTheDocument();
    expect(screen.getAllByText('Combined cohort 1')).toHaveLength(1);
    expect(screen.getByText('Cohort course reference · #1')).toBeInTheDocument();
    expect(screen.getByText('Cohort venue reference · #1')).toBeInTheDocument();
    expect(screen.getByText('Duplicate section name · #1')).toBeInTheDocument();
    expect(screen.getByText('Duplicate venue code · #1')).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Review record' }).some((link) => link.getAttribute('href') === '/configure?tab=institution&entity_type=combined_cohort&entity_id=1')).toBe(true);
  });

  it('explains why orphan assignments have no editor link', async () => {
    getMasterReadiness.mockResolvedValueOnce({ data: { counts: {}, issues: [{
      code: 'ORPHAN_SECTION_ASSIGNMENT', message: 'Assignment #102 references a missing section.', tab: 'assignments', entity_id: 102, severity: 'error',
      target: { tab: 'assignments', entity_type: 'assignment', entity_id: 102, course_id: 404 },
      reference_ids: { section_subjects: [102] },
    }] } });
    render(<MasterDataReadiness />);
    expect(await screen.findByText(/Cannot open this finding until its missing section or course reference is restored/)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Review record' })).not.toBeInTheDocument();
  });

  it('groups assignment findings for one section and gives them one direct editor link', async () => {
    getMasterReadiness.mockResolvedValueOnce({ data: { counts: {}, issues: [
      { code: 'OVER_QUOTA', message: 'II AIML-A requires 41 slots against a 36-slot weekly limit.', tab: 'assignments', entity_id: 501, severity: 'error', decision_status: 'UNRESOLVED_SOURCE_APPROVAL_REQUIRED', target: { tab: 'assignments', entity_type: 'assignment', entity_id: 501, section_id: 681 } },
      { code: 'MISSING_FACULTY', message: 'Course #207 has no valid lead instructor.', tab: 'assignments', entity_id: 502, severity: 'error', decision_status: 'UNRESOLVED_SOURCE_APPROVAL_REQUIRED', target: { tab: 'assignments', entity_type: 'assignment', entity_id: 502, section_id: 681, course_id: 207 } },
    ] } });
    render(<MasterDataReadiness />);
    expect(await screen.findByText('II AIML-A')).toBeInTheDocument();
    expect(screen.getByText(/Demand 41 · configured target 36 \(source approval needed\) · Course #207 · instructor missing/)).toBeInTheDocument();
    expect(screen.getByText('Source approval needed')).toBeInTheDocument();
    const findingsDisclosure = screen.getByLabelText('Show findings and evidence for II AIML-A');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    fireEvent.click(findingsDisclosure);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText(/II AIML-A requires 41 slots against a 36-slot weekly limit/)).toBeInTheDocument();
    expect(screen.getByText(/Course #207 has no valid lead instructor/)).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Review assignments' })).toHaveLength(1);
    expect(screen.getByRole('link', { name: 'Review assignments' })).toHaveAttribute('href', '/configure?tab=assignments&section_id=681');
  });

  it('shows retry feedback on failure and a clear empty result after retry', async () => {
    getMasterReadiness.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({ data: { counts: {}, issues: [] } });
    render(<MasterDataReadiness />);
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
    expect(await screen.findByRole('link', { name: 'Review assignments' })).toHaveAttribute('href', '/configure?tab=assignments&section_id=9');
    fireEvent.click(screen.getByLabelText('Show findings and evidence for Section 9'));
    expect(screen.getByText('Expected values')).toBeInTheDocument();
    expect(screen.getByText(/FACULTY_REFERENCE/)).toBeInTheDocument();
  });

  it('labels unapproved quota comparisons clearly and omits empty JSON and raw row IDs', async () => {
    getMasterReadiness.mockResolvedValueOnce({ data: { counts: {}, issues: [{
      code: 'OVER_QUOTA', message: 'II AIML-A requires 41 slots against a 36-slot weekly limit.', tab: 'assignments', entity_id: 501, severity: 'error',
      decision_status: 'UNRESOLVED_SOURCE_APPROVAL_REQUIRED',
      target: { tab: 'assignments', entity_type: 'assignment', entity_id: 501, section_id: 681 },
      current_values: { assigned_slots: 41 }, expected_values: { weekly_limit: 36 }, reference_ids: { section_subjects: [342, 403] },
      source_evidence: { source: 'configured_readiness_rule', rule_code: 'SECTION_WEEKLY_QUOTA' },
    }, {
      code: 'MISSING_FACULTY', message: 'Course #207 has no valid lead instructor.', tab: 'assignments', entity_id: 502, severity: 'error',
      decision_status: 'UNRESOLVED_SOURCE_APPROVAL_REQUIRED', target: { tab: 'assignments', entity_type: 'assignment', entity_id: 502, section_id: 681 },
      expected_values: {}, reference_ids: [],
    }] } });
    render(<MasterDataReadiness />);
    const disclosure = await screen.findByLabelText('Show findings and evidence for II AIML-A');
    expect(screen.getByText(/Demand 41 · configured target 36 \(source approval needed\)/)).toBeInTheDocument();
    fireEvent.click(disclosure);
    expect(screen.getByText('Configured comparison · source approval needed')).toBeInTheDocument();
    expect(screen.getByText('2 related records')).toBeInTheDocument();
    expect(screen.queryByText('342')).not.toBeInTheDocument();
    expect(screen.queryByText('403')).not.toBeInTheDocument();
    expect(screen.queryByText('{}')).not.toBeInTheDocument();
    expect(screen.queryByText('Expected values')).not.toBeInTheDocument();
  });

  it('switches between list and card views and persists the selection', async () => {
    render(<MasterDataReadiness />);
    const cardBtn = await screen.findByRole('button', { name: 'Show readiness findings as cards' });
    const listBtn = screen.getByRole('button', { name: 'Show readiness findings as a list' });
    expect(listBtn).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(cardBtn);
    expect(cardBtn).toHaveAttribute('aria-pressed', 'true');
    expect(window.localStorage.getItem('vfstr_configure_readiness_view')).toBe('grid');
    expect(screen.getAllByRole('button', { name: 'View details' }).length).toBeGreaterThan(0);
  });

  it('resolves section names from sectionList, classifies issue groups accurately, filters by year, and sorts A-Z', async () => {
    getMasterReadiness.mockResolvedValueOnce({
      data: {
        counts: {},
        issues: [
          { code: 'CATALOG_ASSIGNMENT_DEMAND_MISMATCH', message: 'Demand differs for course 22LB001.', tab: 'assignments', entity_id: 51, severity: 'warning', target: { tab: 'assignments', section_id: 682, course_id: 206 } },
          { code: 'CATALOG_ASSIGNMENT_DEMAND_MISMATCH', message: 'Demand differs for course 22AM201.', tab: 'assignments', entity_id: 52, severity: 'warning', target: { tab: 'assignments', section_id: 681, course_id: 130 } },
          { code: 'POTENTIAL_FACULTY_CAP_EXCEEDED', message: 'Dr. Ada Lovelace has 20 mapped curriculum periods versus 16 effective configured hours.', tab: 'faculty', entity_id: 441, severity: 'warning', target: { tab: 'faculty', entity_id: 441 } },
          { code: 'MISSING_INSTRUCTOR', message: 'IV AIML-A, course #300: lecture demand has no valid lead instructor.', tab: 'assignments', entity_id: 53, severity: 'error', target: { tab: 'assignments', section_id: 701, course_id: 300 } },
        ],
      },
    });
    const sections = [
      { id: 681, name: 'II AIML-A', label: 'A', branch_id: 1, year_level: 2, strength: 60, academic_year_id: 1, is_active: true },
      { id: 682, name: 'II AIML-B', label: 'B', branch_id: 1, year_level: 2, strength: 60, academic_year_id: 1, is_active: true },
      { id: 701, name: 'IV AIML-A', label: 'A', branch_id: 1, year_level: 4, strength: 60, academic_year_id: 1, is_active: true },
    ];
    render(<MasterDataReadiness sectionList={sections} />);
    fireEvent.change(await screen.findByRole('combobox', { name: 'Filter by severity' }), { target: { value: 'all' } });
    // Real section names + faculty name instead of raw IDs
    const recordsRegion = await screen.findByLabelText('Readiness review records');
    const getRecordTitles = () => Array.from(recordsRegion.querySelectorAll('button[aria-label^="Show findings and evidence for "]'))
      .map((el) => el.getAttribute('aria-label')?.replace('Show findings and evidence for ', ''));
    expect(getRecordTitles()).toEqual(['Dr. Ada Lovelace', 'II AIML-A', 'II AIML-B', 'IV AIML-A']);
    expect(recordsRegion.textContent).not.toContain('Section 681');
    expect(recordsRegion.textContent).not.toContain('Section 682');
    // Year filter works
    fireEvent.change(screen.getByRole('combobox', { name: 'Filter by year level' }), { target: { value: '4' } });
    expect(getRecordTitles()).toEqual(['IV AIML-A']);
    // Section filter works and duplicate category dropdown is gone
    fireEvent.change(screen.getByRole('combobox', { name: 'Filter by year level' }), { target: { value: 'all' } });
    fireEvent.change(screen.getByRole('combobox', { name: 'Filter by section' }), { target: { value: '682' } });
    expect(getRecordTitles()).toEqual(['II AIML-B']);
    expect(screen.queryByRole('combobox', { name: 'Filter by category' })).not.toBeInTheDocument();
  });
});
