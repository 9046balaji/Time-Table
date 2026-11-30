import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { VenueMasterProfile } from '../VenueMasterProfile';

describe('VenueMasterProfile list density', () => {
  it('does not display empty zero category counts while venues are loading', () => {
    render(<VenueMasterProfile roomList={[]} loading />);
    expect(screen.getByRole('button', { name: 'All (…)'})).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Classrooms \(…\)/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'All (0)' })).not.toBeInTheDocument();
  });

  it('starts in the compact table view and keeps cards available', () => {
    render(<VenueMasterProfile roomList={[
      { id: 1, code: 'NB-101', capacity: 66, room_type: 'classroom', block: 'New Block' },
    ]} />);

    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show venues as a table' })).toHaveAttribute('aria-pressed', 'true');

    fireEvent.click(screen.getByRole('button', { name: 'Show venues as cards' }));
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show venues as cards' })).toHaveAttribute('aria-pressed', 'true');
  });
});
