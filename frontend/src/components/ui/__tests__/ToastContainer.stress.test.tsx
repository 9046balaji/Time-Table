import React from 'react';
import { render, screen, fireEvent, act } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { ToastContainer } from '../ToastContainer';
import { toast } from '@/hooks/useToast';

describe('ToastContainer & useToast Stress and Accessibility Suite', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    act(() => {
      toast.clear();
    });
  });

  afterEach(() => {
    act(() => {
      toast.clear();
      vi.runOnlyPendingTimers();
    });
    vi.useRealTimers();
    document.body.innerHTML = '';
  });

  it('renders nothing when there are no active toasts', () => {
    const { container } = render(<ToastContainer />);
    expect(container.firstChild).toBeNull();
  });

  it('renders container with role="region" and aria-label="Notifications" when toasts exist', () => {
    render(<ToastContainer />);

    act(() => {
      toast.info('Info Notice', 'General information message');
    });

    const region = screen.getByRole('region', { name: /notifications/i });
    expect(region).toBeInTheDocument();
  });

  // 1. Error Styling & role="alert"
  it('dispatches error toast with red styling and role="alert"', () => {
    render(<ToastContainer />);

    act(() => {
      toast.error('Fatal Solver Error', 'Constraint HC-01 violated in Section A');
    });

    const alertToast = screen.getByRole('alert');
    expect(alertToast).toBeInTheDocument();
    expect(alertToast).toHaveAttribute('aria-live', 'assertive');

    // Verify red styling classes
    expect(alertToast.className).toContain('bg-rose-950/95');
    expect(alertToast.className).toContain('border-rose-700');
    expect(alertToast.className).toContain('text-rose-100');
    expect(alertToast.className).toContain('border-l-rose-500');

    expect(screen.getByText('Fatal Solver Error')).toBeInTheDocument();
    expect(screen.getByText('Constraint HC-01 violated in Section A')).toBeInTheDocument();
  });

  // 2. Success Styling & role="status"
  it('dispatches success toast with green styling and role="status"', () => {
    render(<ToastContainer />);

    act(() => {
      toast.success('Schedule Generated', 'Zero clash schedule generated successfully');
    });

    const statusToast = screen.getByRole('status');
    expect(statusToast).toBeInTheDocument();
    expect(statusToast).toHaveAttribute('aria-live', 'polite');

    // Verify green styling classes
    expect(statusToast.className).toContain('bg-emerald-950/95');
    expect(statusToast.className).toContain('border-emerald-700');
    expect(statusToast.className).toContain('text-emerald-100');
    expect(statusToast.className).toContain('border-l-emerald-500');

    expect(screen.getByText('Schedule Generated')).toBeInTheDocument();
    expect(screen.getByText('Zero clash schedule generated successfully')).toBeInTheDocument();
  });

  // 3. Warning Styling & role="status"
  it('dispatches warning toast with amber styling and role="status"', () => {
    render(<ToastContainer />);

    act(() => {
      toast.warning('Capacity Warning', 'Room capacity close to threshold');
    });

    const warningToast = screen.getByRole('status');
    expect(warningToast).toBeInTheDocument();
    expect(warningToast.className).toContain('bg-amber-950/95');
    expect(warningToast.className).toContain('border-amber-700');
    expect(warningToast.className).toContain('text-amber-100');
    expect(warningToast.className).toContain('border-l-amber-500');
  });

  // 4. Info Styling & role="status"
  it('dispatches info toast with slate styling and role="status"', () => {
    render(<ToastContainer />);

    act(() => {
      toast.info('Cache Refreshed', 'Master data cache updated');
    });

    const infoToast = screen.getByRole('status');
    expect(infoToast).toBeInTheDocument();
    expect(infoToast.className).toContain('bg-slate-900/95');
    expect(infoToast.className).toContain('border-slate-700');
    expect(infoToast.className).toContain('text-slate-100');
    expect(infoToast.className).toContain('border-l-blue-500');
  });

  // 5. Auto-Dismissal Timings: Success (4000ms) vs Error (6000ms)
  it('auto-dismisses success toast after 4000ms', () => {
    render(<ToastContainer />);

    act(() => {
      toast.success('Auto Dismiss Success', 'Should disappear in 4s');
    });

    expect(screen.getByText('Auto Dismiss Success')).toBeInTheDocument();

    // Advance 3900ms -> should still be present
    act(() => {
      vi.advanceTimersByTime(3900);
    });
    expect(screen.getByText('Auto Dismiss Success')).toBeInTheDocument();

    // Advance remaining 200ms -> should be dismissed
    act(() => {
      vi.advanceTimersByTime(200);
    });
    expect(screen.queryByText('Auto Dismiss Success')).not.toBeInTheDocument();
  });

  it('keeps error toast visible at 4000ms and auto-dismisses at 6000ms', () => {
    render(<ToastContainer />);

    act(() => {
      toast.error('Long Lived Error', 'Errors stay visible longer for comprehension');
    });

    expect(screen.getByText('Long Lived Error')).toBeInTheDocument();

    // Advance 4000ms -> error toast must STILL be visible
    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(screen.getByText('Long Lived Error')).toBeInTheDocument();

    // Advance remaining 2050ms -> should now be dismissed
    act(() => {
      vi.advanceTimersByTime(2050);
    });
    expect(screen.queryByText('Long Lived Error')).not.toBeInTheDocument();
  });

  it('honors custom duration for auto-dismissal', () => {
    render(<ToastContainer />);

    act(() => {
      toast.show('info', 'Fast Toast', 'Fast', 1500);
    });

    expect(screen.getByText('Fast Toast')).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(1400);
    });
    expect(screen.getByText('Fast Toast')).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(200);
    });
    expect(screen.queryByText('Fast Toast')).not.toBeInTheDocument();
  });

  // 6. Manual Dismiss Button
  it('dismisses toast immediately when clicking the close button', () => {
    render(<ToastContainer />);

    act(() => {
      toast.success('Manual Dismiss Target');
    });

    expect(screen.getByText('Manual Dismiss Target')).toBeInTheDocument();

    const dismissBtn = screen.getByRole('button', { name: /dismiss notification/i });
    fireEvent.click(dismissBtn);

    expect(screen.queryByText('Manual Dismiss Target')).not.toBeInTheDocument();
  });

  // 7. Capped Queue (Max 4 Visible Toasts)
  it('caps visible toasts to a maximum of 4, dropping older toasts', () => {
    render(<ToastContainer />);

    act(() => {
      toast.info('Toast 1');
      toast.info('Toast 2');
      toast.info('Toast 3');
      toast.info('Toast 4');
      toast.info('Toast 5');
      toast.info('Toast 6');
    });

    // Toasts 1 and 2 should be evicted; toasts 3, 4, 5, 6 should be visible
    expect(screen.queryByText('Toast 1')).not.toBeInTheDocument();
    expect(screen.queryByText('Toast 2')).not.toBeInTheDocument();
    expect(screen.getByText('Toast 3')).toBeInTheDocument();
    expect(screen.getByText('Toast 4')).toBeInTheDocument();
    expect(screen.getByText('Toast 5')).toBeInTheDocument();
    expect(screen.getByText('Toast 6')).toBeInTheDocument();
  });

  // 8. Bulk Clear
  it('clears all active toasts when toast.clear() is invoked', () => {
    render(<ToastContainer />);

    act(() => {
      toast.error('Err 1');
      toast.warning('Warn 2');
      toast.success('Succ 3');
    });

    expect(screen.getByText('Err 1')).toBeInTheDocument();
    expect(screen.getByText('Warn 2')).toBeInTheDocument();
    expect(screen.getByText('Succ 3')).toBeInTheDocument();

    act(() => {
      toast.clear();
    });

    expect(screen.queryByText('Err 1')).not.toBeInTheDocument();
    expect(screen.queryByText('Warn 2')).not.toBeInTheDocument();
    expect(screen.queryByText('Succ 3')).not.toBeInTheDocument();
  });

  // 9. Timer Registry Cleanup on Dismiss
  it('clears pending timer from timer registry upon manual dismissal', () => {
    render(<ToastContainer />);

    let toastId: string = '';
    act(() => {
      toastId = toast.success('Target Toast', 'Will dismiss early', 5000);
    });

    expect(screen.getByText('Target Toast')).toBeInTheDocument();
    expect(toast.getPendingTimersCount()).toBe(1);

    // Manually dismiss
    act(() => {
      toast.dismiss(toastId);
    });

    expect(screen.queryByText('Target Toast')).not.toBeInTheDocument();
    expect(toast.getPendingTimersCount()).toBe(0);

    // Advance time past original 5000ms duration - no errors or redundant notifications
    act(() => {
      vi.advanceTimersByTime(6000);
    });
    expect(toast.getPendingTimersCount()).toBe(0);
  });

  // 10. Timer Cleanup on Queue Eviction
  it('cleans up pending timers for evicted toasts when queue exceeds 4 items', () => {
    render(<ToastContainer />);

    act(() => {
      toast.info('Item 1', undefined, 10000);
      toast.info('Item 2', undefined, 10000);
      toast.info('Item 3', undefined, 10000);
      toast.info('Item 4', undefined, 10000);
    });

    expect(toast.getPendingTimersCount()).toBe(4);

    // Add 2 more items to evict Item 1 and Item 2
    act(() => {
      toast.info('Item 5', undefined, 10000);
      toast.info('Item 6', undefined, 10000);
    });

    // Should only have 4 active timers remaining for Items 3, 4, 5, 6
    expect(toast.getPendingTimersCount()).toBe(4);
    expect(screen.queryByText('Item 1')).not.toBeInTheDocument();
    expect(screen.queryByText('Item 2')).not.toBeInTheDocument();
  });

  // 11. Timer Cleanup on clearAll
  it('clears all active timers from registry when clearAll is invoked', () => {
    render(<ToastContainer />);

    act(() => {
      toast.error('Err A', undefined, 10000);
      toast.warning('Warn B', undefined, 10000);
      toast.success('Succ C', undefined, 10000);
    });

    expect(toast.getPendingTimersCount()).toBe(3);

    act(() => {
      toast.clearAll();
    });

    expect(toast.getPendingTimersCount()).toBe(0);
    expect(screen.queryByText('Err A')).not.toBeInTheDocument();
  });
});
