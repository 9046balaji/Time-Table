import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

const confirmMasterDeletionMock = vi.hoisted(() => vi.fn());
vi.mock('@/lib/master-delete-review', () => ({ confirmMasterDeletion: confirmMasterDeletionMock }));

import { VenueMasterProfile } from '../VenueMasterProfile';

describe('VenueMasterProfile list density', () => {
  it('provides a semantic keyboard control to open venue details from the table', async () => {
    render(<VenueMasterProfile roomList={[
      { id: 10, code: 'ACCESS-10', capacity: 30, room_type: 'classroom' },
    ]} />);

    fireEvent.click(screen.getByRole('button', { name: 'Show venues as a table' }));
    const viewDetails = screen.getByRole('button', { name: 'View details for venue ACCESS-10' });
    expect(viewDetails).toBeInTheDocument();
    fireEvent.click(viewDetails);
    expect(screen.getByRole('dialog')).toHaveTextContent('Venue ACCESS-10 Master Dossier');
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('does not display empty zero category counts while venues are loading', () => {
    render(<VenueMasterProfile roomList={[]} loading />);
    expect(screen.getByRole('button', { name: 'All (…)'})).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Classrooms \(…\)/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'All (0)' })).not.toBeInTheDocument();
  });

  it('disables loading pulse animation when reduced motion is requested', () => {
    const { container } = render(<VenueMasterProfile roomList={[]} loading />);
    expect(container.querySelector('.animate-pulse')).toHaveClass('motion-reduce:animate-none');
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

  it('shows imported rooms with unknown classification and makes them filterable', () => {
    render(<VenueMasterProfile roomList={[
      {
        id: 44,
        code: 'N-110',
        room_type: 'unspecified',
        capacity: 60,
        block: 'UNSPECIFIED',
        floor: undefined,
        gpu_capable: false,
      },
    ]} />);

    expect(screen.getByRole('row', { name: /N-110/ })).toHaveTextContent('Needs classification');
    expect(screen.getByRole('row', { name: /N-110/ })).toHaveTextContent('Location not recorded');
    expect(screen.getByRole('row', { name: /N-110/ })).toHaveTextContent('Hardware not verified');
    expect(screen.getByRole('button', { name: 'Needs classification (1)' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Needs classification (1)' }));
    expect(screen.getByRole('row', { name: /N-110/ })).toBeInTheDocument();
  });

  it('shows venue aliases beside the canonical room code in table and card views', () => {
    render(<VenueMasterProfile roomList={[
      { id: 11, code: 'NB-607', aliases: ['607', 'OLD-607'], capacity: 66, room_type: 'classroom', block: 'New Block' },
    ]} />);

    fireEvent.click(screen.getByRole('button', { name: 'Show venues as a table' }));
    expect(screen.getByRole('columnheader', { name: 'Aliases' })).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /NB-607/ })).toHaveTextContent('607, OLD-607');
    fireEvent.click(screen.getByRole('button', { name: 'Show venues as cards' }));
    expect(screen.getByText('Also known as:').parentElement).toHaveTextContent('Also known as: 607, OLD-607');
  });

  it('shows virtual venue schedule counts without physical utilization in table and card views', () => {
    render(<VenueMasterProfile roomList={[
      { id: 2, code: 'VIRTUAL-01', capacity: 999, room_type: 'virtual_room', occupied_slots: 12, session_count: 8, utilization_pct: 25 },
    ]} />);

    expect(screen.getByText('N/A (virtual) · 8 scheduled sessions')).toBeInTheDocument();
    expect(screen.queryByText('12 / 48 slots')).not.toBeInTheDocument();
    expect(screen.queryByText('25% utilization')).not.toBeInTheDocument();
    expect(screen.queryByText('999 seats')).not.toBeInTheDocument();
    expect(screen.getByText('N/A (virtual capacity)')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Show venues as cards' }));
    expect(screen.getByText('N/A (virtual) · 8 scheduled sessions')).toBeInTheDocument();
    expect(screen.queryByText('12/48 Slots (25%)')).not.toBeInTheDocument();
  });

  it('retains period utilization for physical venues', () => {
    render(<VenueMasterProfile roomList={[
      { id: 3, code: 'ROOM-01', capacity: 60, room_type: 'classroom', occupied_slots: 36, session_count: 30, utilization_pct: 75 },
    ]} />);

    expect(screen.getByText('36 / 48 slots')).toBeInTheDocument();
    expect(screen.getByText('75% utilization')).toBeInTheDocument();
  });

  it('switches to cards by default at compact viewport widths', async () => {
    vi.stubGlobal('matchMedia', vi.fn().mockReturnValue({
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    render(<VenueMasterProfile roomList={[
      { id: 4, code: 'ROOM-04', capacity: 40, room_type: 'classroom' },
    ]} />);

    await waitFor(() => expect(screen.queryByRole('table')).not.toBeInTheDocument());
    expect(screen.getByRole('button', { name: 'Show venues as cards' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('cancels direct delete after the dependency review without deleting the venue', async () => {
    const onDeleteRoom = vi.fn().mockResolvedValue(undefined);
    confirmMasterDeletionMock.mockResolvedValueOnce(false);
    render(<VenueMasterProfile roomList={[
      { id: 5, code: 'ROOM-05', capacity: 40, room_type: 'classroom' },
    ]} onDeleteRoom={onDeleteRoom} />);

    fireEvent.click(screen.getByRole('button', { name: 'Delete venue ROOM-05' }));

    await waitFor(() => expect(confirmMasterDeletionMock).toHaveBeenCalledWith('rooms', 5, 'venue ROOM-05'));
    expect(onDeleteRoom).not.toHaveBeenCalled();
    expect(screen.getByRole('table')).toBeInTheDocument();
  });

  it('deletes the venue only after the dependency review confirms', async () => {
    const onDeleteRoom = vi.fn().mockResolvedValue(undefined);
    confirmMasterDeletionMock.mockResolvedValueOnce(true);
    render(<VenueMasterProfile roomList={[
      { id: 6, code: 'ROOM-06', capacity: 40, room_type: 'classroom' },
    ]} onDeleteRoom={onDeleteRoom} />);

    fireEvent.click(screen.getByRole('button', { name: 'Delete venue ROOM-06' }));

    await waitFor(() => expect(onDeleteRoom).toHaveBeenCalledWith(6));
    expect(confirmMasterDeletionMock).toHaveBeenCalledWith('rooms', 6, 'venue ROOM-06');
  });
});
