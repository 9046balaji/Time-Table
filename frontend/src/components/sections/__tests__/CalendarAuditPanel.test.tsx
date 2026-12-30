import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { CalendarAuditPanel } from '../CalendarAuditPanel';

const { getActiveInstitutionMeta, getCalendarAudit } = vi.hoisted(() => ({
  getActiveInstitutionMeta: vi.fn(),
  getCalendarAudit: vi.fn(),
}));

vi.mock('@/lib/institutionsApi', () => ({
  INSTITUTION_CHANGE_EVENT: 'vfstr-institution-change',
  getActiveInstitutionMeta,
  institutionsApi: { getCalendarAudit },
}));

describe('CalendarAuditPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getActiveInstitutionMeta.mockReturnValue({ id: 17 });
  });

  it('loads the active institution audit and distinguishes unverified coverage from confirmed gaps', async () => {
    getCalendarAudit.mockResolvedValue({ data: {
      institution_id: 17,
      expected_working_days: ['MON', 'TUE'],
      calendars: [{
        academic_year_id: 4,
        shift_id: 'MORNING',
        status: 'COVERAGE_UNVERIFIED',
        coverage_status: 'UNKNOWN',
        period_coverage_status: 'UNKNOWN',
        expected_days: null,
        covered_days: ['MON'],
        missing_days: [],
        invalid_rows: [],
        invalid_row_count: 0,
        overlap_count: 0,
        teaching_periods_count: 5,
        blocked_intervals_count: 1,
        overlapping_clocks: [],
        intervals: [
          { day: "MON", period: 1, slot_label: "P1", start_time: "08:00", end_time: "08:50", duration_minutes: 50, is_blocked: false },
          { day: "MON", period: -1, slot_label: "Tea break", start_time: "08:50", end_time: "09:05", duration_minutes: 15, is_blocked: true },
        ],
      }, {
        academic_year_id: 5,
        shift_id: 'REGULAR',
        status: 'PARTIAL_EXPECTED_COVERAGE',
        coverage_status: 'PARTIAL',
        period_coverage_status: 'PARTIAL',
        expectation_manifest_status: 'VALID',
        expected_days_source: 'calendar_shift_manifest',
        expected_days: ['MON', 'TUE'],
        expected_periods_by_day: { MON: [1, 2], TUE: [1] },
        covered_days: ['MON'],
        missing_days: ['TUE'],
        period_gaps: [{ day: 'TUE', missing_periods: [1], extra_periods: [] }],
        invalid_rows: [],
        invalid_row_count: 0,
        overlap_count: 0,
        teaching_periods_count: 2,
        blocked_intervals_count: 0,
        overlapping_clocks: [],
      }],
      section_shift_audit: {
        active_sections_count: 1,
        explicitly_profiled_count: 1,
        defaulting_to_regular_count: 0,
        unprofiled_sections: [],
        calendar_bindings: [],
      },
      historical_snapshot_audit: { total_versions: 0, current_versions: {}, archived_versions: {} },
    } });

    render(<CalendarAuditPanel />);

    expect(await screen.findByText('Coverage unverified')).toBeTruthy();
    expect(screen.getByTitle('COVERAGE_UNVERIFIED')).toBeTruthy();
    expect(screen.getAllByText('Unknown').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Expected days: Not established for this scope/)).toBeTruthy();
    expect(screen.getByText(/Calendar shift manifest/i)).toBeTruthy();
    expect(screen.getByText(/Manifest: Valid/i)).toBeTruthy();
    expect(screen.getAllByText(/MON/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/TUE: missing P1/)).toBeTruthy();
    expect(screen.getByText(/neither a pass nor a confirmed failure/)).toBeTruthy();
    expect(screen.getByText(/5 teaching periods/)).toBeTruthy();
    expect(screen.getByText(/View saved periods and breaks \(2\)/)).toBeTruthy();
    expect(screen.getByText(/Tea break/)).toBeTruthy();
    expect(screen.getByText(/08:50–09:05 \(15 min\) · blocked/)).toBeTruthy();
    expect(getCalendarAudit).toHaveBeenCalledWith(17);
  });

  it('does not call the tenant API until an institution is selected', async () => {
    getActiveInstitutionMeta.mockReturnValue(null);

    render(<CalendarAuditPanel />);

    expect(await screen.findByText(/Select an active institution/)).toBeTruthy();
    expect(getCalendarAudit).not.toHaveBeenCalled();
  });

  it('shows API failures without claiming the audit passed', async () => {
    getCalendarAudit.mockRejectedValue(new Error('Permission denied'));

    render(<CalendarAuditPanel />);

    expect(await screen.findByRole('alert')).toHaveTextContent('Calendar audit unavailable: Permission denied');
  });

  it('summarizes large section and snapshot diagnostics behind collapsed disclosures', async () => {
    getCalendarAudit.mockResolvedValue({ data: {
      institution_id: 17,
      calendars: [],
      section_shift_audit: {
        active_sections_count: 44,
        explicitly_profiled_count: 0,
        defaulting_to_regular_count: 44,
        unprofiled_sections: [
          { section_id: 681, section_name: 'II AIML-A', academic_year_id: 2 },
          { section_id: 682, section_name: 'II AIML-B', academic_year_id: 2 },
        ],
        calendar_bindings: [
          { section_id: 681, section_name: 'II AIML-A', academic_year_id: 2, profile_status: 'DEFAULT_REGULAR' },
          { section_id: 682, section_name: 'II AIML-B', academic_year_id: 2, profile_status: 'DEFAULT_REGULAR' },
        ],
      },
      historical_snapshot_audit: {
        total_versions: 50,
        versions_missing_period_snapshot_count: 50,
        versions_missing_period_snapshot: [
          { version_id: 7, version_label: 'V7' },
          { version_id: 77, version_label: 'V77' },
        ],
        current_versions: { total: 50, MISSING: 50 },
        archived_versions: { total: 71, MISSING: 71 },
      },
    } });

    render(<CalendarAuditPanel />);

    expect(await screen.findByText('44 active · 0 explicit · 44 default')).toBeTruthy();
    expect(screen.getByText(/44 active sections currently use the default shift profile/)).toBeTruthy();
    const sectionDetails = screen.getByText('Review section details (2 bindings)').closest('details');
    const snapshotDetails = screen.getByText('Review missing snapshot versions (50)').closest('details');
    expect(sectionDetails?.open).toBe(false);
    expect(snapshotDetails?.open).toBe(false);
    expect(sectionDetails?.querySelector('table')).not.toBeVisible();
    expect(snapshotDetails?.querySelector('span')).not.toBeVisible();

    fireEvent.click(screen.getByText('Review section details (2 bindings)'));
    fireEvent.click(screen.getByText('Review missing snapshot versions (50)'));

    expect(sectionDetails).toHaveTextContent('II AIML-A');
    expect(sectionDetails).toHaveTextContent('II AIML-B');
    expect(sectionDetails).toHaveTextContent('Default regular');
    expect(sectionDetails?.querySelector('table')).toBeVisible();
    expect(snapshotDetails).toHaveTextContent('V7');
    expect(snapshotDetails).toHaveTextContent('V77');
    expect(snapshotDetails?.querySelector('span')).toBeVisible();
    expect(screen.getByText(/Showing the first 2 versions/)).toBeTruthy();
  });

  it('reloads when the active institution changes', async () => {
    getCalendarAudit.mockResolvedValue({ data: { institution_id: 17, calendars: [] } });
    render(<CalendarAuditPanel />);
    await waitFor(() => expect(getCalendarAudit).toHaveBeenCalledWith(17));

    getCalendarAudit.mockResolvedValue({ data: { institution_id: 29, calendars: [] } });
    act(() => window.dispatchEvent(new CustomEvent('vfstr-institution-change', { detail: { id: 29 } })));

    await waitFor(() => expect(getCalendarAudit).toHaveBeenCalledWith(29));
  });
});
