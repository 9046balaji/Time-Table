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
  it('requires institution-owned room data instead of pre-filling another campus defaults', () => {
    render(
      <VenueEditModal
        isOpen
        editingRoom={null}
        onClose={vi.fn()}
        onSave={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(screen.getByRole('radio', { name: /Classroom \(Theory\)/i })).toHaveAttribute('aria-checked', 'false');
    expect(screen.getByRole('spinbutton', { name: 'Venue seating capacity' })).toHaveValue(null);
    expect(screen.getByLabelText('Venue floor')).toHaveValue('');
    expect(screen.getByLabelText(/Block \/ Building Location/)).toHaveValue('');
    expect(screen.getByRole('button', { name: 'Register Master Venue' })).toBeDisabled();
  });

  it('uses roving radio focus and arrow keys to change the venue category', () => {
    render(
      <VenueEditModal
        isOpen
        editingRoom={null}
        onClose={vi.fn()}
        onSave={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    const classroom = screen.getByRole('radio', { name: /Classroom \(Theory\)/i });
    const computerLab = screen.getByRole('radio', { name: /Computer Lab \(General\)/i });
    expect(classroom).toHaveAttribute('tabindex', '0');
    expect(computerLab).toHaveAttribute('tabindex', '-1');

    classroom.focus();
    fireEvent.keyDown(classroom, { key: 'ArrowRight' });

    expect(computerLab).toHaveAttribute('aria-checked', 'true');
    expect(computerLab).toHaveAttribute('tabindex', '0');
    expect(classroom).toHaveAttribute('tabindex', '-1');
    expect(document.activeElement).toBe(computerLab);
  });

  it('uses compact narrow-screen padding and disables entrance motion for reduced-motion users', () => {
    render(
      <VenueEditModal
        isOpen
        editingRoom={room}
        onClose={vi.fn()}
        onSave={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(screen.getByRole('dialog')).toHaveClass('p-4', 'motion-reduce:animate-none');
    expect(screen.getByRole('dialog').parentElement).toHaveClass('p-3', 'motion-reduce:animate-none');
    expect(screen.getByRole('button', { name: 'Close modal' })).toHaveClass('focus-visible:ring-2', 'motion-reduce:transition-none');
  });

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

  it('keeps capacities above 500 intact and exposes the supported numeric range', async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <VenueEditModal
        isOpen
        editingRoom={{ ...room, capacity: 999 }}
        onClose={vi.fn()}
        onSave={onSave}
      />,
    );

    const capacity = screen.getByRole('spinbutton', { name: 'Venue seating capacity' });
    expect(capacity).toHaveAttribute('min', '1');
    expect(capacity).toHaveAttribute('max', '5000');
    expect(capacity).toHaveAttribute('step', '1');
    expect(capacity).toHaveValue(999);

    fireEvent.change(capacity, { target: { value: '2500' } });
    expect(capacity).toHaveValue(2500);
    fireEvent.click(screen.getByRole('button', { name: 'Update Venue Specifications' }));

    await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ capacity: 2500 })));
  });

  it('exposes the supported capacity minimum and maximum', () => {
    const { rerender } = render(
      <VenueEditModal
        isOpen
        editingRoom={{ ...room, capacity: 1 }}
        onClose={vi.fn()}
        onSave={vi.fn().mockResolvedValue(undefined)}
      />,
    );
    const minimum = screen.getByRole('spinbutton', { name: 'Venue seating capacity' });
    expect(minimum).toHaveAttribute('min', '1');
    expect(minimum).toHaveAttribute('max', '5000');

    rerender(
      <VenueEditModal
        isOpen
        editingRoom={{ ...room, capacity: 5000 }}
        onClose={vi.fn()}
        onSave={vi.fn().mockResolvedValue(undefined)}
      />,
    );
    const maximum = screen.getByRole('spinbutton', { name: 'Venue seating capacity' });
    expect(maximum).toHaveAttribute('min', '1');
    expect(maximum).toHaveAttribute('max', '5000');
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
    expect(screen.getByRole('button', { name: 'Keep Venue' }).className).toContain('focus-visible:ring-2');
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

