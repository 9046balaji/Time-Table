import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { FacultyMasterProfile } from '../FacultyMasterProfile';

describe('FacultyMasterProfile list density', () => {
  it('does not display an empty zero count while faculty records are loading', () => {
    render(<FacultyMasterProfile facultyList={[]} loading />);
    expect(screen.getByRole('button', { name: 'All (…)'})).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'All (0)' })).not.toBeInTheDocument();
  });

  it('starts in the compact table view and keeps cards available', () => {
    render(<FacultyMasterProfile facultyList={[
      { id: 1, name: 'Dr. Asha Rao', designation: 'Assistant Professor', employee_id: 'VF-001' },
    ]} />);

    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show faculty as a table' })).toHaveAttribute('aria-pressed', 'true');

    fireEvent.click(screen.getByRole('button', { name: 'Show faculty as cards' }));
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show faculty as cards' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'Inspect schedule dossier for Dr. Asha Rao' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Edit Dr. Asha Rao' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Inspect schedule dossier for Dr. Asha Rao' }).closest('[role="button"]')).toBeNull();
  });

  it('keeps the tablet toolbar in a wrapping layout without removing filters or actions', () => {
    render(<FacultyMasterProfile facultyList={[]} />);

    expect(screen.getByTestId('faculty-toolbar').className).toContain('grid-cols-1');
    expect(screen.getByTestId('faculty-roster-filters').className).toContain('flex-wrap');
    expect(screen.getByTestId('faculty-toolbar-actions').className).toContain('flex-wrap');
    for (const label of ['All (0)', 'Professors', 'Associate Profs', 'Assistant Profs', 'Near Cap', 'Overloaded']) {
      expect(screen.getByRole('button', { name: label })).toBeInTheDocument();
    }
    expect(screen.getByRole('button', { name: /Add Instructor/ })).toBeInTheDocument();
  });

  it('scopes by selected schedule while keeping All records explicit and unknown data visible', () => {
    render(<FacultyMasterProfile facultyList={[
      { id: 1, name: 'Scheduled Instructor', designation: 'Assistant Professor', current_weekly_hours: 8, assigned_sections: ['II AIML-A'], subjects_taught: ['CS101'] },
      { id: 2, name: 'No Load Instructor', designation: 'Assistant Professor', current_weekly_hours: 0, assigned_sections: [], subjects_taught: [] },
      { id: 3, name: 'Unknown Instructor', designation: 'Assistant Professor', current_weekly_hours: null, assigned_sections: null },
    ]} activeVersionLabel="V89" />);

    const scope = screen.getByRole('combobox', { name: 'Filter faculty by selected schedule workload' });
    expect(scope).toHaveValue('ALL');
    expect(screen.getByRole('option', { name: 'Scheduled (1)' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'No schedule workload (1)' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Unknown status (1)' })).toBeInTheDocument();
    expect(screen.getByText('Unknown Instructor')).toBeInTheDocument();

    fireEvent.change(scope, { target: { value: 'SCHEDULED' } });
    expect(screen.getByText('Scheduled Instructor')).toBeInTheDocument();
    expect(screen.queryByText('No Load Instructor')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('2 outside it');

    fireEvent.change(scope, { target: { value: 'UNKNOWN' } });
    expect(screen.getByRole('row', { name: /Unknown Instructor/ })).toHaveTextContent('Unknown');
    fireEvent.change(scope, { target: { value: 'ALL' } });
    expect(screen.getByText('No Load Instructor')).toBeInTheDocument();
  });

  it('classifies every row as unknown when the selected-version query has no evidence', () => {
    render(<FacultyMasterProfile facultyList={[
      { id: 1, name: 'Roster Instructor', designation: 'Assistant Professor', current_weekly_hours: 0, assigned_sections: [] },
      { id: 2, name: 'Second Instructor', designation: 'Assistant Professor', current_weekly_hours: 0, assigned_sections: [] },
    ]} />);
    expect(screen.getByRole('option', { name: 'No schedule workload (0)' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Unknown status (2)' })).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Roster Instructor/ })).toHaveTextContent('Unknown');
    expect(screen.getByRole('row', { name: /Second Instructor/ })).toHaveTextContent('Unknown');
  });

  it('does not infer a workload cap when none is recorded', () => {
    render(<FacultyMasterProfile facultyList={[
      { id: 1, name: 'Uncapped Instructor', designation: 'Assistant Professor', current_weekly_hours: 35 },
      { id: 2, name: 'Capped Instructor', designation: 'Assistant Professor', current_weekly_hours: 35, max_hours_per_week: 16 },
    ]} />);

    expect(screen.getByRole('row', { name: /Uncapped Instructor/ })).toHaveTextContent('35h scheduled · cap not recorded');
    expect(screen.getByRole('row', { name: /Uncapped Instructor/ })).not.toHaveTextContent('/ 16h');
    expect(screen.getByRole('row', { name: /Capped Instructor/ })).toHaveTextContent('35h scheduled / 16h configured cap (219%)');

    fireEvent.click(screen.getByRole('button', { name: 'Overloaded' }));
    expect(screen.getByRole('row', { name: /Capped Instructor/ })).toBeInTheDocument();
    expect(screen.queryByRole('row', { name: /Uncapped Instructor/ })).not.toBeInTheDocument();
  });
});
