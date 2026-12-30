import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ScheduleDataLoadNotice } from './ScheduleDataLoadNotice';

describe('ScheduleDataLoadNotice', () => {
  it('shows failed resources and offers an explicit retry action', () => {
    const onRetry = vi.fn();
    render(<ScheduleDataLoadNotice resources={['sections', 'faculty timetable']} onRetry={onRetry} />);

    expect(screen.getByRole('alert')).toHaveTextContent('sections, faculty timetable');
    fireEvent.click(screen.getByRole('button', { name: 'Retry loading' }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it('does not render for a successful load or valid empty result', () => {
    const { container } = render(<ScheduleDataLoadNotice resources={[]} onRetry={() => undefined} />);
    expect(container).toBeEmptyDOMElement();
  });
});
