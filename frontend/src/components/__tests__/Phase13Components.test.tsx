import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { FacultyAvailabilityMatrix } from '../faculty/FacultyAvailabilityMatrix';
import { ConstraintConfigPanel } from '../constraints/ConstraintConfigPanel';
import { UniversalColumnMapper } from '../import/UniversalColumnMapper';

describe('Phase 13 Self-Service UI Components', () => {
  it('FacultyAvailabilityMatrix cycles states on click', () => {
    const onChange = vi.fn();
    render(
      <FacultyAvailabilityMatrix
        days={['SUN', 'MON']}
        periods={[1, 2]}
        value={{}}
        onChange={onChange}
        facultyName="Dr. Layla"
      />
    );
    fireEvent.click(screen.getByRole('button', { name: 'SUN Period 1: AVAILABLE' }));
    expect(onChange).toHaveBeenCalledWith({ SUN: { 1: 'PREFERRED' } });
  });

  it('ConstraintConfigPanel displays enforcement mode, impact counts, and edits weight', () => {
    const onToggle = vi.fn();
    const onWeight = vi.fn();
    const onParam = vi.fn();
    render(
      <ConstraintConfigPanel
        code="SC-05"
        name="Room Capacity Fit"
        isActive={true}
        isLocked={false}
        weight={50}
        parameters={{ max_waste_pct: 25 }}
        impact={{
          code: 'SC-05',
          enforcement_mode: 'EXECUTABLE_SOFT',
          is_active: true,
          affected_sections: 12,
          affected_faculty: 20,
          affected_rooms: 8,
        }}
        onToggleActive={onToggle}
        onWeightChange={onWeight}
        onParameterChange={onParam}
      />
    );
    expect(screen.getByText('EXECUTABLE_SOFT')).toBeTruthy();
    expect(screen.getByText('12')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Penalty Weight'), { target: { value: '75' } });
    expect(onWeight).toHaveBeenCalledWith(75);
  });

  it('UniversalColumnMapper updates mapping and counts missing required fields', () => {
    const onChange = vi.fn();
    render(
      <UniversalColumnMapper
        sourceHeaders={['Cohort', 'Code', 'Instructor']}
        mapping={{ section_name: 'Cohort' }}
        onChange={onChange}
      />
    );
    expect(screen.getByText('1 required field(s) unmapped')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Course Code *'), { target: { value: 'Code' } });
    expect(onChange).toHaveBeenCalledWith({ section_name: 'Cohort', subject_code: 'Code' });
  });
});
