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
});
