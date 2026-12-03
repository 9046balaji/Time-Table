import { describe, expect, it } from 'vitest';
import { describeWhatsAppTestOutcome } from '../whatsappTestOutcome';

describe('describeWhatsAppTestOutcome', () => {
  it('says a console result was simulated, not sent', () => {
    const outcome = describeWhatsAppTestOutcome('SIMULATED', 'PDF', '+919876543210');
    expect(outcome.kind).toBe('info');
    expect(outcome.title).toBe('Simulation Only');
    expect(outcome.message).toContain('no WhatsApp message was sent');
  });

  it('distinguishes gateway acceptance from confirmed recipient delivery', () => {
    const outcome = describeWhatsAppTestOutcome('ACCEPTED', 'text', '+919876543210');
    expect(outcome.title).toBe('Accepted by Gateway');
    expect(outcome.message).toContain('delivery is not confirmed');
  });

  it('reports not-connected as a warning', () => {
    const outcome = describeWhatsAppTestOutcome('NOT_CONNECTED', 'text', '+919876543210', 'Scan the pairing QR');
    expect(outcome.kind).toBe('warning');
    expect(outcome.message).toBe('Scan the pairing QR');
  });
});
