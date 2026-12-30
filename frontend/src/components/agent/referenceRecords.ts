export function referenceRecords(payload: unknown, resource: string): unknown[] {
  if (Array.isArray(payload)) return payload;
  if (payload && typeof payload === 'object' && Array.isArray((payload as { items?: unknown }).items)) {
    return (payload as { items: unknown[] }).items;
  }
  throw new Error(`${resource} returned an unexpected response format.`);
}
