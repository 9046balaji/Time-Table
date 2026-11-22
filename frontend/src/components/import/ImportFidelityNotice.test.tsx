import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ImportFidelityNotice } from '@/components/import/ImportFidelityNotice';

describe('ImportFidelityNotice', () => {
  it('announces legacy workbook fidelity limits and parser warnings', () => {
    render(<ImportFidelityNotice fidelity={{
      status: 'LEGACY_DISPLAY_ONLY',
      roundtrip_metadata_present: false,
      warnings: ['Stable session IDs cannot be recovered.'],
    }} />);

    expect(screen.getByRole('status', { name: 'Workbook import fidelity' }))
      .toHaveTextContent('Legacy display import: not lossless');
    expect(screen.getByText(/Stable session IDs cannot be recovered/)).toBeInTheDocument();
    expect(screen.getByText(/multi-period spans cannot be recovered/)).toBeInTheDocument();
  });

  it('shows when canonical round-trip metadata is present', () => {
    render(<ImportFidelityNotice fidelity={{
      status: 'CANONICAL_ROUNDTRIP',
      roundtrip_metadata_present: true,
      warnings: [],
    }} />);

    expect(screen.getByRole('status', { name: 'Workbook import fidelity' }))
      .toHaveTextContent('Round-trip metadata verified');
    expect(screen.getByText(/session IDs, faculty links, and period spans/)).toBeInTheDocument();
  });
});
