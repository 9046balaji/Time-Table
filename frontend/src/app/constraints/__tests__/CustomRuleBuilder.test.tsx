import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { CustomRuleBuilder } from '../CustomRuleBuilder';

describe('CustomRuleBuilder', () => {
  it('switches rule actions visually and emits clean typed parameters without raw JSON typing', () => {
    const onChange = vi.fn();
    render(
      <CustomRuleBuilder
        parametersJson={JSON.stringify({ kind: 'pin_slot', section: 'II CSE-A', subject_code: 'CS301', day: 'MON', period: 3 })}
        ruleType="HARD"
        onChange={onChange}
      />
    );

    const actionSelect = screen.getByLabelText(/Rule Action/i);
    fireEvent.change(actionSelect, { target: { value: 'faculty_allowed_sections' } });
    expect(onChange).toHaveBeenCalled();
    const [nextJson, nextType] = onChange.mock.calls[0];
    expect(nextType).toBe('HARD');
    expect(JSON.parse(nextJson)).toEqual({
      kind: 'faculty_allowed_sections',
      faculty_name: 'Dr. Rao',
      allowed_sections: ['II CSE-A', 'II CSE-B'],
    });
  });

  it('switches suggested type to SOFT when choosing soft preference rules', () => {
    const onChange = vi.fn();
    render(
      <CustomRuleBuilder
        parametersJson={JSON.stringify({ kind: 'ban_slot', day: 'MON', period: 4 })}
        ruleType="HARD"
        onChange={onChange}
      />
    );

    fireEvent.change(screen.getByLabelText(/Rule Action/i), { target: { value: 'prefer_day' } });
    const [nextJson, nextType] = onChange.mock.calls[0];
    expect(nextType).toBe('SOFT');
    expect(JSON.parse(nextJson).kind).toBe('prefer_day');
  });

  it('supports Sunday and extended periods P9-P16 in visual rule authoring', () => {
    const onChange = vi.fn();
    render(
      <CustomRuleBuilder
        parametersJson={JSON.stringify({ kind: 'ban_slot', day: 'MON', period: 1 })}
        ruleType="HARD"
        onChange={onChange}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: 'SUN' }));
    fireEvent.click(screen.getByRole('button', { name: 'P12' }));
    expect(JSON.parse(onChange.mock.calls[0][0]).day).toBe('SUN');
    expect(JSON.parse(onChange.mock.calls[1][0]).period).toBe(12);
  });

  it('preserves P9-P16 when saving allowed-period and daily-cap rules', () => {
    const windowChange = vi.fn();
    render(
      <CustomRuleBuilder
        parametersJson={JSON.stringify({ kind: 'time_window', section: 'II CSE-A', allowed_days: ['MON'] })}
        ruleType="HARD"
        onChange={windowChange}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: 'P12' }));
    expect(JSON.parse(windowChange.mock.calls[0][0]).allowed_periods).toEqual([12]);
  });

  it('preserves daily caps through P16 and exposes compiler-supported year levels', () => {
    const onChange = vi.fn();
    render(
      <CustomRuleBuilder
        parametersJson={JSON.stringify({ kind: 'max_daily_periods', section: 'II CSE-A', max_periods: 3 })}
        ruleType="HARD"
        onChange={onChange}
      />
    );

    fireEvent.change(screen.getByLabelText(/Max Periods Per Day/i), { target: { value: '16' } });
    expect(JSON.parse(onChange.mock.calls[0][0]).max_periods).toBe(16);

    fireEvent.change(screen.getByLabelText('Year Level'), { target: { value: '8' } });
    expect(JSON.parse(onChange.mock.calls[1][0]).year_level).toBe(8);
  });

  it('offers tenant-loaded faculty names for preference and availability rules while allowing custom text', () => {
    const onChange = vi.fn();
    const view = render(
      <CustomRuleBuilder
        parametersJson={JSON.stringify({ kind: 'prefer_day', faculty_name: 'Dr. Rao', allowed_days: ['MON'] })}
        ruleType="SOFT"
        facultyNames={['Dr. Rao', 'Prof. Example']}
        onChange={onChange}
      />
    );

    const facultyField = screen.getByLabelText(/Faculty Name/i);
    expect(facultyField).toHaveAttribute('list');
    const listId = facultyField.getAttribute('list');
    const suggestedNames = Array.from(document.querySelectorAll(`#${listId} option`)).map((option) => option.getAttribute('value'));
    expect(suggestedNames).toEqual(['Dr. Rao', 'Prof. Example']);
    fireEvent.change(facultyField, { target: { value: 'Prof. Example' } });
    const selectedJson = onChange.mock.calls.at(-1)![0] as string;
    expect(JSON.parse(selectedJson).faculty_name).toBe('Prof. Example');
    view.rerender(
      <CustomRuleBuilder
        parametersJson={selectedJson}
        ruleType="SOFT"
        facultyNames={['Dr. Rao', 'Prof. Example']}
        onChange={onChange}
      />
    );
    expect(screen.getByLabelText(/Faculty Name/i)).toHaveValue('Prof. Example');
    fireEvent.change(screen.getByLabelText(/Faculty Name/i), { target: { value: 'New Faculty Name' } });
    expect(JSON.parse(onChange.mock.calls.at(-1)![0]).faculty_name).toBe('New Faculty Name');
  });
});
