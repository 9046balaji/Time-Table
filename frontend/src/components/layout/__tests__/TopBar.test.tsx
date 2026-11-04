import React from 'react';
import { render, screen, act } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { TopBar } from '../TopBar';
import { saveActiveVersion } from '@/lib/persistence';

// Mock getApiBaseUrl
vi.mock('@/lib/api', () => ({
  getApiBaseUrl: () => 'http://localhost:8000',
}));

describe('TopBar Responsive and Active Version Indicator Tests', () => {
  beforeEach(() => {
    localStorage.clear();

    // Mock matchMedia for useTheme
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      value: vi.fn().mockImplementation((query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    });

    // Mock global fetch for unread telemetry events
    global.fetch = vi.fn().mockImplementation(() =>
      Promise.resolve({
        json: () => Promise.resolve([]),
      })
    ) as any;
  });

  it('renders the active version badge when an active version is configured', async () => {
    saveActiveVersion('5', 'version_id', 'Version 5.0 (Zero Clash)', '2026-11-04 11:00');

    await act(async () => {
      render(
        <TopBar
          isSidebarCollapsed={false}
          onToggleSidebar={vi.fn()}
          onOpenCommandPalette={vi.fn()}
          onOpenHelp={vi.fn()}
          onToggleMobileMenu={vi.fn()}
        />
      );
    });

    // Find the version badge element by title or text
    const badge = screen.getByTitle(/Version 5\.0/i);
    expect(badge).toBeInTheDocument();

    // Verify critical responsive classes on the badge
    expect(badge.className).toContain('hidden');
    expect(badge.className).toContain('md:inline-flex');
    expect(badge.className).toContain('max-w-[180px]');
    expect(badge.className).toContain('lg:max-w-[260px]');
    expect(badge.className).toContain('xl:max-w-[320px]');
    expect(badge.className).toContain('truncate');
    expect(badge.className).toContain('shrink-0');

    // Verify label text
    expect(screen.getByText(/Version 5\.0/i)).toBeInTheDocument();

    // Verify timestamp span has hidden lg:inline
    const tsSpan = badge.querySelector('.hidden.lg\\:inline');
    expect(tsSpan).not.toBeNull();
    expect(tsSpan?.textContent).toContain('2026-11-04 11:00');
  });

  it('maintains min-w-0 on the left container to guarantee flexbox truncation', async () => {
    saveActiveVersion('5', 'version_id', 'V#5', '2026-11-04');

    let container: HTMLElement;
    await act(async () => {
      const res = render(
        <TopBar
          isSidebarCollapsed={false}
          onToggleSidebar={vi.fn()}
          onOpenCommandPalette={vi.fn()}
          onOpenHelp={vi.fn()}
          onToggleMobileMenu={vi.fn()}
        />
      );
      container = res.container;
    });

    // Left container
    const leftContainer = container!.querySelector('.min-w-0');
    expect(leftContainer).not.toBeNull();
    expect(leftContainer?.className).toContain('flex');
    expect(leftContainer?.className).toContain('items-center');

    // Title truncation
    const title = screen.getByText(/Department of ACSE Timetable Management/i);
    expect(title.className).toContain('truncate');
  });

  it('updates reactively when a custom vfstr-version-change event is dispatched', async () => {
    await act(async () => {
      render(
        <TopBar
          isSidebarCollapsed={false}
          onToggleSidebar={vi.fn()}
          onOpenCommandPalette={vi.fn()}
          onOpenHelp={vi.fn()}
          onToggleMobileMenu={vi.fn()}
        />
      );
    });

    // Dispatch event wrapped in act
    await act(async () => {
      window.dispatchEvent(
        new CustomEvent('vfstr-version-change', {
          detail: { id: '42', label: 'Draft V42', ts: '2026-11-04 12:00' },
        })
      );
    });

    const badge = screen.getByTitle(/Draft V42/i);
    expect(badge).toBeInTheDocument();
    expect(screen.getByText(/Draft V42/i)).toBeInTheDocument();
    expect(badge.className).toContain('md:inline-flex');
  });
});
