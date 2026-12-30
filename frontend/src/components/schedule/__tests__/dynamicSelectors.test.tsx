import React from 'react';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { StackScheduleView } from '../StackScheduleView';
import { TimetableToolbar } from '@/components/timetable/TimetableToolbar';

describe('tenant-driven schedule selectors', () => {
  it('renders only the year and branch options supplied by section records', () => {
    render(
      <TimetableToolbar
        activeFilter="ALL"
        setActiveFilter={vi.fn()}
        stats={{ clashes: 0 }}
        searchQuery=""
        setSearchQuery={vi.fn()}
        onPrint={vi.fn()}
        distinctSubjects={[]}
        highlightSubject={null}
        setHighlightSubject={vi.fn()}
        sectionYearFilter="V"
        onSelectYearFilter={vi.fn()}
        sectionBranchFilter="BIO-X"
        onSelectBranchFilter={vi.fn()}
        yearFilterOptions={[{ value: 'V', label: 'V Year' }]}
        branchFilterOptions={[{ value: 'BIO-X', label: 'Biology Systems' }]}
      />,
    );

    const yearSelect = screen.getByTitle('Filter by Academic Year');
    const branchSelect = screen.getByTitle('Filter by Branch');
    expect(within(yearSelect).getByRole('option', { name: 'V Year' })).toHaveValue('V');
    expect(within(yearSelect).queryByRole('option', { name: 'I Year' })).not.toBeInTheDocument();
    expect(within(branchSelect).getByRole('option', { name: 'Biology Systems' })).toHaveValue('BIO-X');
    expect(within(branchSelect).queryByRole('option', { name: 'AIML' })).not.toBeInTheDocument();
  });

  it('does not invent cohorts when no institution cohort options are provided', () => {
    render(
      <StackScheduleView
        selectedCohort=""
        setSelectedCohort={vi.fn()}
        stackSections={[]}
        entries={[]}
        onCellClick={vi.fn()}
      />,
    );

    const cohortSelect = screen.getByLabelText('Active Cohort:');
    expect(cohortSelect).toBeDisabled();
    expect(within(cohortSelect).getByRole('option', { name: 'No configured cohorts' })).toHaveValue('');
    expect(screen.getByRole('status')).toHaveTextContent('No configured year, branch, and shift cohorts are available');
    expect(within(cohortSelect).queryByRole('option', { name: /AIML/i })).not.toBeInTheDocument();
  });

  it('forwards selected dynamic scope values to the page handlers', () => {
    const onSelectYearFilter = vi.fn();
    const onSelectBranchFilter = vi.fn();
    render(
      <TimetableToolbar
        activeFilter="ALL"
        setActiveFilter={vi.fn()}
        stats={{ clashes: 0 }}
        searchQuery=""
        setSearchQuery={vi.fn()}
        onPrint={vi.fn()}
        distinctSubjects={[]}
        highlightSubject={null}
        setHighlightSubject={vi.fn()}
        sectionYearFilter="ALL"
        onSelectYearFilter={onSelectYearFilter}
        sectionBranchFilter="ALL"
        onSelectBranchFilter={onSelectBranchFilter}
        yearFilterOptions={[{ value: '8', label: 'Year 8' }]}
        branchFilterOptions={[{ value: 'CIVIL-X', label: 'Civic Computing' }]}
      />,
    );

    fireEvent.change(screen.getByTitle('Filter by Academic Year'), { target: { value: '8' } });
    fireEvent.change(screen.getByTitle('Filter by Branch'), { target: { value: 'CIVIL-X' } });
    expect(onSelectYearFilter).toHaveBeenCalledWith('8');
    expect(onSelectBranchFilter).toHaveBeenCalledWith('CIVIL-X');
  });

  it('renders and forwards tenant-derived faculty department and branch filters', () => {
    const onSelectDeptFilter = vi.fn();
    render(
      <TimetableToolbar
        activeFilter="ALL"
        setActiveFilter={vi.fn()}
        stats={{ clashes: 0 }}
        searchQuery=""
        setSearchQuery={vi.fn()}
        onPrint={vi.fn()}
        distinctSubjects={[]}
        highlightSubject={null}
        setHighlightSubject={vi.fn()}
        mode="faculty"
        facultyDeptFilter="ALL"
        onSelectDeptFilter={onSelectDeptFilter}
        facultyDepartmentOptions={[
          { value: 'DEPARTMENT:BIOSCIENCE', label: 'Department · BioScience' },
          { value: 'DEPARTMENT_ID:77', label: 'Unassigned department (ID 77)' },
          { value: 'BRANCH:BIO-X', label: 'Branch · Biology Systems' },
        ]}
      />,
    );

    const departmentSelect = screen.getByTitle('Filter by Department or Branch');
    expect(within(departmentSelect).getByRole('option', { name: 'Department · BioScience' })).toHaveValue('DEPARTMENT:BIOSCIENCE');
    expect(within(departmentSelect).queryByRole('option', { name: 'ACSE' })).not.toBeInTheDocument();
    fireEvent.change(departmentSelect, { target: { value: 'BRANCH:BIO-X' } });
    expect(onSelectDeptFilter).toHaveBeenCalledWith('BRANCH:BIO-X');
  });
});
