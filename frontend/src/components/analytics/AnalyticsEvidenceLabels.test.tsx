import '@testing-library/jest-dom/vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { MetricRibbon } from './MetricRibbon';
import { ConstraintRadarChart } from './Solver/ConstraintRadarChart';
import { RevisionClashTrajectory } from './Solver/RevisionClashTrajectory';
import { MultiAgentDecisionsChart } from './Solver/MultiAgentDecisionsChart';
import { FacultyAicteCapChart } from './Faculty/FacultyAicteCapChart';
import { DiurnalTeachingCurve } from './Faculty/DiurnalTeachingCurve';
import { SwissCheeseGapIndex } from './Welfare/SwissCheeseGapIndex';
import { ClashAnalyticsChart } from './ClashAnalyticsChart';
import { ProtectedSlotMatrix } from './Curriculum/ProtectedSlotMatrix';
import { SectionQuotaTracker } from './Curriculum/SectionQuotaTracker';
import { FacultyFatigueHistogram } from './Faculty/FacultyFatigueHistogram';
import { VenueCapacityScatter } from './Space/VenueCapacityScatter';

describe('analytics evidence labels', () => {
  it('shows missing metrics as not measured instead of success or zero', () => {
    const { container } = render(
      <>
        <MetricRibbon data={{}} />
        <ConstraintRadarChart data={[]} />
        <RevisionClashTrajectory data={[]} />
        <MultiAgentDecisionsChart data={[]} />
        <FacultyAicteCapChart data={[]} />
        <DiurnalTeachingCurve data={[]} />
        <SwissCheeseGapIndex data={[]} />
        <ClashAnalyticsChart data={[]} />
        <ProtectedSlotMatrix data={[]} />
        <SectionQuotaTracker data={[]} />
      </>,
    );

    expect(screen.getAllByText('Not measured').length).toBeGreaterThan(0);
    expect(screen.getByText('Constraint scores not measured.')).toBeInTheDocument();
    expect(screen.getByText('Version clash history not measured.')).toBeInTheDocument();
    expect(screen.getByText('Agent activity not measured.')).toBeInTheDocument();
    expect(screen.getByText('AICTE cap comparison not measured.')).toBeInTheDocument();
    expect(screen.getByText('Diurnal teaching data not measured.')).toBeInTheDocument();
    expect(screen.getByText('Clash data not measured')).toBeInTheDocument();
    expect(screen.getByText('Protected-window status not measured.')).toBeInTheDocument();
    expect(screen.getByText('Section quota comparison not measured.')).toBeInTheDocument();
    expect(screen.queryByText(/Perfect Compliance|100%|Zero Clash|100% Conflict Free|100% Satisfied/)).not.toBeInTheDocument();
  });

  it('renders the backend evidence field names instead of hiding measured values', () => {
    const { container } = render(
      <>
        <ConstraintRadarChart data={[{
          constraint: 'HC-01', name: 'Room Exclusivity', score: null,
          violations: 3, type: 'Hard', status: 'RECORDED_VIOLATIONS',
        }]} />
        <SectionQuotaTracker data={[{
          section: 'II Analytics A', year_level: 2, actual_hours: 33,
          target_quota: null, compliance: null,
        }]} />
        <SwissCheeseGapIndex data={[{
          cohort: '2nd Year', reference_baseline: null,
          observed_idle_gaps: 4, comparison_status: 'NO_APPROVED_BASELINE',
        }]} />
        <FacultyFatigueHistogram data={[{
          day: 'MON', 'Observed 1-2h': 0, 'Observed 3-4h': 2,
          'Observed exactly 5h': 1, 'Observed over 5h': 0,
        }]} />
        <VenueCapacityScatter data={[{
          entry_id: 1, room_code: 'AN-1', section_name: 'II Analytics A',
          subject_code: 'AN101', capacity: 60, strength: 40, block: 'AN',
          fit_status: 'capacity_sufficient', ratio: 1.5,
        }]} />
      </>,
    );

    expect(screen.getByText('3')).toBeInTheDocument();
    expect(screen.getByText('33h')).toBeInTheDocument();
    expect(container).toHaveTextContent('33h / target not configured');
    fireEvent.click(screen.getByText('View observed gap values'));
    expect(screen.getByText(/2nd Year/)).toBeInTheDocument();
    expect(screen.getByText(/baseline not configured/)).toBeInTheDocument();
    fireEvent.click(screen.getByText('View daily counts'));
    expect(screen.getByText('2')).toBeInTheDocument();
    expect(screen.getByText('1')).toBeInTheDocument();
    expect(screen.getByText('1 scheduled room records')).toBeInTheDocument();
    expect(screen.getByText(/Capacity sufficient \(1\)/)).toBeInTheDocument();
  });
});
