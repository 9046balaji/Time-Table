import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { VenueEditModal } from '../VenueEditModal';

const room = {
  id: 7,
  code: 'NB607',
  room_type: 'classroom',
  capacity: 72,
  floor: '6',
  block: 'Aryabhatta Bhavan / U-Block',
  gpu_capable: false,
  is_available: true,
  aliases: ['607'],
};

describe('VenueEditModal', () => {
  it('persists aliases, special types, and operational availability', async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <VenueEditModal
        isOpen
        editingRoom={room}
        onClose={vi.fn()}
        onSave={onSave}
      />,
    );

    fireEvent.change(screen.getByLabelText('Alternate room codes'), { target: { value: '607, NB-607' } });
    fireEvent.click(screen.getByRole('radio', { name: /Project Room/i }));
    fireEvent.click(screen.getByRole('switch', { name: /Available for scheduling/i }));
    fireEvent.click(screen.getByRole('button', { name: 'Update Venue Specifications' }));

    await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({
      room_type: 'project_room',
      is_available: false,
      aliases: ['607', 'NB-607'],
    })));
  });

  it('requires one inline confirmation before deletion', () => {
    const onDelete = vi.fn().mockResolvedValue(undefined);
    render(
      <VenueEditModal
        isOpen
        editingRoom={room}
        onClose={vi.fn()}
        onSave={vi.fn().mockResolvedValue(undefined)}
        onDelete={onDelete}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Delete Venue' }));
    expect(onDelete).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirm delete' }));
    expect(onDelete).toHaveBeenCalledWith(7);
  });

  it('announces mutation errors and disables submission while saving', () => {
    render(
      <VenueEditModal
        isOpen
        editingRoom={room}
        onClose={vi.fn()}
        onSave={vi.fn().mockResolvedValue(undefined)}
        isSaving
        mutationError="Venue code already exists."
      />,
    );

    expect(screen.getByRole('alert')).toHaveTextContent('Venue code already exists.');
    expect(screen.getByRole('button', { name: 'Saving venue…' })).toBeDisabled();
  });
});

