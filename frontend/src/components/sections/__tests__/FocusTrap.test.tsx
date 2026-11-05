import React from 'react';
import { act, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { useFocusTrap } from '@/hooks/useFocusTrap';

function Dialog() {
  const ref = useFocusTrap<HTMLDivElement>(true);
  return <div ref={ref} role="dialog"><button>Close</button><input aria-label="Record name" /></div>;
}

it('does not steal focus when someone starts entering data before delayed autofocus', () => {
  vi.useFakeTimers();
  try {
    render(<Dialog />);
    const input = screen.getByLabelText('Record name');
    input.focus();
    act(() => vi.advanceTimersByTime(60));
    expect(input).toHaveFocus();
  } finally { vi.useRealTimers(); }
});
