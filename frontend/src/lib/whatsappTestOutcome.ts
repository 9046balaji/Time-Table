export type WhatsAppTestOutcome = {
  title: string;
  message: string;
  kind: 'success' | 'info' | 'warning';
};

export function describeWhatsAppTestOutcome(
  status: unknown,
  artifact: string,
  destination: string,
  detail?: unknown,
): WhatsAppTestOutcome {
  switch (String(status || '').toUpperCase()) {
    case 'SIMULATED':
      return {
        title: 'Simulation Only',
        message: `Console mode recorded the ${artifact} test for ${destination}; no WhatsApp message was sent.`,
        kind: 'info',
      };
    case 'ACCEPTED':
      return {
        title: 'Accepted by Gateway',
        message: `The WhatsApp gateway accepted the ${artifact} test for ${destination}; recipient delivery is not confirmed.`,
        kind: 'info',
      };
    case 'DELIVERED':
      return {
        title: 'Test Delivered',
        message: `The ${artifact} test was delivered to ${destination}.`,
        kind: 'success',
      };
    case 'NOT_CONNECTED':
      return {
        title: 'WhatsApp Not Connected',
        message: typeof detail === 'string' ? detail : 'Pair the WhatsApp session before sending a test.',
        kind: 'warning',
      };
    default:
      return {
        title: 'Dispatch Failed',
        message: `The ${artifact} test was not accepted by the WhatsApp gateway.`,
        kind: 'warning',
      };
  }
}
