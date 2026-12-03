import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { MasterReadinessCounts } from '../MasterReadinessCounts';

describe('MasterReadinessCounts', () => {
  it('labels findings, severity, and approval decision as overlapping dimensions', () => {
    const issues = Array.from({ length: 423 }, (_, index) => ({
      code: `FINDING_${index}`,
      message: 'Finding',
      tab: 'assignments',
      entity_id: index,
      severity: index < 122 ? 'error' : 'warning',
      decision_status: index < 410 ? 'UNRESOLVED_SOURCE_APPROVAL_REQUIRED' : 'ACTION_REQUIRED',
    }));
    render(<MasterReadinessCounts report={{ counts: {}, issues }} />);

    expect(screen.getByText('423')).toBeInTheDocument();
    expect(screen.getByText('122')).toBeInTheDocument();
    expect(screen.getByText('410')).toBeInTheDocument();
    expect(screen.getByText(/separate, overlapping counts/)).toBeInTheDocument();
    expect(screen.getByText(/not automatically queued for approval/)).toBeInTheDocument();
    expect(screen.queryByText(/awaiting approval/i)).not.toBeInTheDocument();
  });
});
