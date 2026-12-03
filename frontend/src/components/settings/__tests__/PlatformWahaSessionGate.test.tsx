import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { PlatformWahaSessionGate } from '../PlatformWahaSessionGate';

describe('PlatformWahaSessionGate', () => {
  it('shows the platform-admin-only state and hides global controls for tenant admins', () => {
    render(
      <PlatformWahaSessionGate isPlatformAdmin={false}>
        <button>Unlink / Re-pair</button>
        <img alt="WhatsApp Pairing QR Code" />
      </PlatformWahaSessionGate>,
    );

    expect(screen.getByRole('status')).toHaveTextContent('platform administrators only');
    expect(screen.queryByRole('button', { name: 'Unlink / Re-pair' })).not.toBeInTheDocument();
    expect(screen.queryByRole('img', { name: 'WhatsApp Pairing QR Code' })).not.toBeInTheDocument();
  });

  it('renders the shared controls for a platform administrator', () => {
    render(
      <PlatformWahaSessionGate isPlatformAdmin>
        <button>Unlink / Re-pair</button>
      </PlatformWahaSessionGate>,
    );

    expect(screen.getByRole('button', { name: 'Unlink / Re-pair' })).toBeInTheDocument();
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });
});
