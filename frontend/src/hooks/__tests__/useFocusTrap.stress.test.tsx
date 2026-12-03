import React, { useState, useRef } from 'react';
import { render, fireEvent, screen, act } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { useFocusTrap, FocusTrapOptions } from '../useFocusTrap';

interface ModalHarnessProps {
  isOpen: boolean;
  onClose?: () => void;
  options?: Partial<FocusTrapOptions>;
  hasHiddenElements?: boolean;
  hasHiddenPanel?: boolean;
  onlyOneElement?: boolean;
  noElements?: boolean;
}

function ModalHarness({
  isOpen,
  onClose,
  options,
  hasHiddenElements = false,
  hasHiddenPanel = false,
  onlyOneElement = false,
  noElements = false,
}: ModalHarnessProps) {
  const containerRef = useFocusTrap<HTMLDivElement>({
    isOpen,
    onClose,
    ...options,
  });

  if (!isOpen) return null;

  return (
    <div ref={containerRef} role="dialog" aria-modal="true" data-testid="modal-container" tabIndex={-1}>
      {noElements ? (
        <p>No interactive elements here</p>
      ) : onlyOneElement ? (
        <button data-testid="single-btn">Single Button</button>
      ) : (
        <>
          <button data-testid="first-btn">First Button</button>
          {hasHiddenElements && (
            <>
              <button data-testid="disabled-btn" disabled>
                Disabled Button
              </button>
              <button data-testid="aria-hidden-btn" aria-hidden="true">
                Aria Hidden
              </button>
              <button data-testid="display-none-btn" style={{ display: 'none' }}>
                Display None
              </button>
              <button data-testid="visibility-hidden-btn" style={{ visibility: 'hidden' }}>
                Visibility Hidden
              </button>
            </>
          )}
          <input data-testid="middle-input" placeholder="Middle Input" />
          <a data-testid="middle-link" href="#test">
            Link
          </a>
          <button data-testid="last-btn">Last Button</button>
          {hasHiddenPanel && (
            <div data-testid="hidden-panel" hidden tabIndex={0}>
              <button data-testid="hidden-panel-btn">Hidden Panel Action</button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function FullFlowApp() {
  const [modalOpen, setModalOpen] = useState(false);
  const [removedInitiator, setRemovedInitiator] = useState(false);

  return (
    <div>
      {!removedInitiator ? (
        <button data-testid="initiating-btn" onClick={() => setModalOpen(true)}>
          Open Modal
        </button>
      ) : (
        <span>Initiator Removed</span>
      )}
      <button data-testid="secondary-btn" onClick={() => setRemovedInitiator(true)}>
        Remove Initiator
      </button>

      <ModalHarness isOpen={modalOpen} onClose={() => setModalOpen(false)} />
    </div>
  );
}

describe('useFocusTrap Comprehensive Stress & Edge-Case Suite', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    document.body.style.overflow = '';
  });

  afterEach(() => {
    act(() => {
      vi.runOnlyPendingTimers();
    });
    vi.useRealTimers();
    document.body.innerHTML = '';
  });

  // 1. Escape Listener Verification
  it('triggers onClose and stops propagation on Escape keydown', () => {
    const handleClose = vi.fn();
    render(<ModalHarness isOpen={true} onClose={handleClose} />);

    const event = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    const preventDefaultSpy = vi.spyOn(event, 'preventDefault');
    const stopPropagationSpy = vi.spyOn(event, 'stopPropagation');

    document.dispatchEvent(event);

    expect(handleClose).toHaveBeenCalledTimes(1);
    expect(preventDefaultSpy).toHaveBeenCalled();
    expect(stopPropagationSpy).toHaveBeenCalled();
  });

  // 2. Tab Forward Wrap
  it('wraps Tab from last element back to first element', () => {
    render(<ModalHarness isOpen={true} />);

    const firstBtn = screen.getByTestId('first-btn');
    const lastBtn = screen.getByTestId('last-btn');

    lastBtn.focus();
    expect(document.activeElement).toBe(lastBtn);

    fireEvent.keyDown(document, { key: 'Tab' });
    expect(document.activeElement).toBe(firstBtn);
  });

  // 3. Shift+Tab Reverse Wrap
  it('wraps Shift+Tab from first element to last element', () => {
    render(<ModalHarness isOpen={true} />);

    const firstBtn = screen.getByTestId('first-btn');
    const lastBtn = screen.getByTestId('last-btn');

    firstBtn.focus();
    expect(document.activeElement).toBe(firstBtn);

    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(lastBtn);
  });

  it('ignores focusable descendants of inactive hidden tab panels', () => {
    render(<ModalHarness isOpen hasHiddenPanel />);

    const firstBtn = screen.getByTestId('first-btn');
    const lastBtn = screen.getByTestId('last-btn');
    const hiddenPanelButton = screen.getByTestId('hidden-panel-btn');
    expect(hiddenPanelButton.closest('[hidden]')).toBeInTheDocument();

    lastBtn.focus();
    fireEvent.keyDown(document, { key: 'Tab' });
    expect(document.activeElement).toBe(firstBtn);

    firstBtn.focus();
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(lastBtn);
  });

  // 4. Focus Outside Trap Recovery
  it('redirects focus back inside modal if focus lands outside', () => {
    render(
      <div>
        <button data-testid="outside-btn">Outside</button>
        <ModalHarness isOpen={true} />
      </div>
    );

    const outsideBtn = screen.getByTestId('outside-btn');
    const firstBtn = screen.getByTestId('first-btn');
    const lastBtn = screen.getByTestId('last-btn');

    // Case A: Outside element focused, user presses Tab -> jumps to first element
    outsideBtn.focus();
    expect(document.activeElement).toBe(outsideBtn);
    fireEvent.keyDown(document, { key: 'Tab' });
    expect(document.activeElement).toBe(firstBtn);

    // Case B: Outside element focused, user presses Shift+Tab -> jumps to last element
    outsideBtn.focus();
    expect(document.activeElement).toBe(outsideBtn);
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(lastBtn);
  });

  // 5. Disabled and Hidden Elements Excluded
  it('skips disabled, aria-hidden, display:none, and visibility:hidden elements', () => {
    render(<ModalHarness isOpen={true} hasHiddenElements={true} />);

    const firstBtn = screen.getByTestId('first-btn');
    const lastBtn = screen.getByTestId('last-btn');

    firstBtn.focus();
    expect(document.activeElement).toBe(firstBtn);

    // From first button, Shift+Tab should land on lastBtn (ignoring any hidden/disabled elements)
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(lastBtn);

    // From last button, Tab should wrap to firstBtn
    fireEvent.keyDown(document, { key: 'Tab' });
    expect(document.activeElement).toBe(firstBtn);
  });

  // 6. Single Focusable Element Wrap
  it('keeps focus on single focusable element on Tab and Shift+Tab', () => {
    render(<ModalHarness isOpen={true} onlyOneElement={true} />);

    const singleBtn = screen.getByTestId('single-btn');
    singleBtn.focus();

    fireEvent.keyDown(document, { key: 'Tab' });
    expect(document.activeElement).toBe(singleBtn);

    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(singleBtn);
  });

  // 7. Zero Focusable Elements Graceful Handling
  it('prevents default without crashing when container has no focusable elements', () => {
    render(<ModalHarness isOpen={true} noElements={true} />);

    const tabEvent = new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true });
    const preventDefaultSpy = vi.spyOn(tabEvent, 'preventDefault');

    document.dispatchEvent(tabEvent);
    expect(preventDefaultSpy).toHaveBeenCalled();
  });

  // 8. Focus Restoration to Initiating Element
  it('returns focus to the initiating element when modal closes', () => {
    render(<FullFlowApp />);

    const initiatingBtn = screen.getByTestId('initiating-btn');
    initiatingBtn.focus();
    expect(document.activeElement).toBe(initiatingBtn);

    // Open modal
    fireEvent.click(initiatingBtn);
    expect(screen.getByTestId('modal-container')).toBeInTheDocument();

    // Advance timer for initial focus inside modal
    act(() => {
      vi.advanceTimersByTime(50);
    });
    expect(document.activeElement).toBe(screen.getByTestId('first-btn'));

    // Close modal via Escape
    fireEvent.keyDown(document, { key: 'Escape' });

    // Verify modal is unmounted and focus returned to initiatingBtn
    expect(screen.queryByTestId('modal-container')).not.toBeInTheDocument();
    expect(document.activeElement).toBe(initiatingBtn);
  });

  // 9. Focus Restoration When Initiating Element Is Removed From DOM
  it('does not crash if initiating element was removed from DOM before close', () => {
    const { rerender } = render(
      <div>
        <button id="temp-initiator">Temporary</button>
      </div>
    );

    const tempBtn = document.getElementById('temp-initiator')!;
    tempBtn.focus();
    expect(document.activeElement).toBe(tempBtn);

    // Mount modal
    const handleClose = vi.fn();
    rerender(<ModalHarness isOpen={true} onClose={handleClose} />);

    // Remove the temporary button from DOM
    tempBtn.remove();
    expect(document.getElementById('temp-initiator')).toBeNull();

    // Close modal -> should not throw error trying to focus unmounted element
    expect(() => {
      rerender(<ModalHarness isOpen={false} onClose={handleClose} />);
    }).not.toThrow();
  });

  // 10. initialFocusRef Support
  function ModalWithCustomInitialFocus({ isOpen }: { isOpen: boolean }) {
    const customRef = useRef<HTMLInputElement>(null);
    const containerRef = useFocusTrap<HTMLDivElement>({
      isOpen,
      initialFocusRef: customRef,
    });

    if (!isOpen) return null;

    return (
      <div ref={containerRef} role="dialog">
        <button data-testid="default-btn">Default</button>
        <input ref={customRef} data-testid="custom-target" placeholder="Target" />
      </div>
    );
  }

  it('focuses custom initialFocusRef if specified', () => {
    render(<ModalWithCustomInitialFocus isOpen={true} />);

    act(() => {
      vi.advanceTimersByTime(50);
    });

    expect(document.activeElement).toBe(screen.getByTestId('custom-target'));
  });

  // 11. lockScroll Disabled
  it('honors lockScroll: false option without mutating body overflow', () => {
    document.body.style.overflow = 'auto';
    render(<ModalHarness isOpen={true} options={{ lockScroll: false }} />);

    expect(document.body.style.overflow).toBe('auto');
  });
});
