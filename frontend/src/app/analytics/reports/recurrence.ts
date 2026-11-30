export type ReportFrequency = 'weekly' | 'monthly';

export function getRecurrenceDays(frequency: ReportFrequency): Array<{ label: string; value: number }> {
  if (frequency === 'weekly') {
    return ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
      .map((label, value) => ({ label, value }));
  }
  return Array.from({ length: 28 }, (_, index) => ({ label: String(index + 1), value: index + 1 }));
}
