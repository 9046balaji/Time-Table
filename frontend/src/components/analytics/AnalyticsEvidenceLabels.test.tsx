import '@testing-library/jest-dom/vitest';
import { render, screen } from '@testing-library/react';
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

describe('analytics evidence labels', () => {
  it('shows missing metrics as not measured instead of success or zero', () => {
    render(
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
});
