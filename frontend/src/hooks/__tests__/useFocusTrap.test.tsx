import React from 'react';
import { render, fireEvent, screen } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { useFocusTrap } from '../useFocusTrap';

function TestModal({ isOpen, onClose }: { isOpen: boolean; onClose: () => void }) {
  const containerRef = useFocusTrap<HTMLDivElement>(isOpen, onClose);

  if (!isOpen) return null;

  return (
    <div ref={containerRef} role="dialog" aria-modal="true" data-testid="modal">
      <button data-testid="btn-1">First</button>
      <input data-testid="input-1" placeholder="middle" />
      <button data-testid="btn-2">Last</button>
    </div>
  );
}

describe('useFocusTrap Hook', () => {
  beforeEach(() => {
    document.body.style.overflow = '';
  });

  afterEach(() => {
    document.body.innerHTML = '';
  });

  it('locks body scroll when open and restores on close', () => {
    const handleClose = vi.fn();
    const { rerender } = render(<TestModal isOpen={true} onClose={handleClose} />);

    expect(document.body.style.overflow).toBe('hidden');

    rerender(<TestModal isOpen={false} onClose={handleClose} />);
    expect(document.body.style.overflow).toBe('');
  });

  it('calls onClose on Escape keydown', () => {
    const handleClose = vi.fn();
    render(<TestModal isOpen={true} onClose={handleClose} />);

    fireEvent.keyDown(document, { key: 'Escape' });
    expect(handleClose).toHaveBeenCalledTimes(1);
  });

  it('traps Tab focus to first element when on last element', () => {
    const handleClose = vi.fn();
    render(<TestModal isOpen={true} onClose={handleClose} />);

    const btn1 = screen.getByTestId('btn-1');
    const btn2 = screen.getByTestId('btn-2');

    btn2.focus();
    expect(document.activeElement).toBe(btn2);

    fireEvent.keyDown(document, { key: 'Tab' });
    expect(document.activeElement).toBe(btn1);
  });

  it('traps Shift+Tab focus to last element when on first element', () => {
    const handleClose = vi.fn();
    render(<TestModal isOpen={true} onClose={handleClose} />);

    const btn1 = screen.getByTestId('btn-1');
    const btn2 = screen.getByTestId('btn-2');

    btn1.focus();
    expect(document.activeElement).toBe(btn1);

    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(btn2);
  });
});
