import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { CustomRuleBuilder } from '../CustomRuleBuilder';

describe('CustomRuleBuilder room type', () => {
  it('preserves a custom institution room type while retaining standard suggestions', () => {
    const onChange = vi.fn();
    render(
      <CustomRuleBuilder
        parametersJson={JSON.stringify({ kind: 'require_room_type', subject_code: 'CS301', room_type: 'computer_lab' })}
        ruleType="HARD"
        onChange={onChange}
      />
    );

    const roomType = screen.getByLabelText('Required Room Type');
    fireEvent.change(roomType, { target: { value: 'architecture_studio' } });

    expect(JSON.parse(onChange.mock.calls[0][0]).room_type).toBe('architecture_studio');
    expect(document.querySelector('#builder-room-type-options option[value="computer_lab"]')).toBeTruthy();
    expect(document.querySelector('#builder-room-type-options option[value="gpu_lab"]')).toBeTruthy();
  });
});
