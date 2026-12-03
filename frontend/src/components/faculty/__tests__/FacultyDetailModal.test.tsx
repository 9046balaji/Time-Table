import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { Faculty } from '@/lib/types';
import { FacultyDetailModal } from '../FacultyDetailModal';

const faculty = { id: 1, name: 'Dr. Test Faculty' } as Faculty;

const createProps = (activeModalTab: 'SCHEDULE' | 'ANALYTICS' | 'COURSES' | 'PREFERENCES' = 'SCHEDULE') => ({
  selectedFaculty: faculty,
  selectedFacultyIndex: 0,
  filteredFacultyLength: 1,
  onClose: vi.fn(),
  onPrevFaculty: vi.fn(),
  onNextFaculty: vi.fn(),
  onOpenEditModal: vi.fn(),
  activeModalTab,
  setActiveModalTab: vi.fn(),
  facultySchedule: [],
  loadingSchedule: false,
  selectedSlotDetail: null,
  setSelectedSlotDetail: vi.fn(),
  onCopySchedule: vi.fn(),
  onPrintSchedule: vi.fn(),
  copiedToast: false,
});

describe('FacultyDetailModal', () => {
  it('links each keyboard-operable tab to its tab panel', () => {
    const props = createProps();
    render(<FacultyDetailModal {...props} />);

    const tabs = screen.getAllByRole('tab');
    expect(tabs).toHaveLength(4);
    for (const tab of tabs) {
      expect(document.getElementById(tab.getAttribute('aria-controls') ?? '')).toHaveAttribute(
        'aria-labelledby',
        tab.id,
      );
      expect(tab).toHaveClass('focus-visible:ring-2');
      expect(tab).toHaveClass('motion-reduce:transition-none');
    }

    const schedule = screen.getByRole('tab', { name: /Weekly Schedule/ });
    const analytics = screen.getByRole('tab', { name: /Workload & Compliance/ });
    expect(schedule).toHaveAttribute('tabindex', '0');
    expect(analytics).toHaveAttribute('tabindex', '-1');

    fireEvent.keyDown(schedule, { key: 'ArrowRight' });
    expect(props.setActiveModalTab).toHaveBeenCalledWith('ANALYTICS');
    expect(analytics).toHaveFocus();
  });

  it('uses reduced-motion-safe entrance effects for dossier panels', () => {
    const { container } = render(<FacultyDetailModal {...createProps('ANALYTICS')} />);

    expect(screen.getByRole('tab', { name: /Workload & Compliance/ })).toHaveAttribute('tabindex', '0');
    const animatedPanels = Array.from(container.querySelectorAll('.animate-in'));
    expect(animatedPanels.length).toBeGreaterThan(0);
    expect(animatedPanels.every((panel) => panel.classList.contains('motion-reduce:animate-none'))).toBe(true);
  });
});
