/** Parse an explicit configured year level without guessing from section names. */
export function parseAcademicYearLevel(value: unknown): number | undefined {
  if (typeof value === 'number') {
    return Number.isSafeInteger(value) && value > 0 ? value : undefined;
  }
  if (typeof value !== 'string') return undefined;

  const normalized = value.trim().toUpperCase().replace(/[_-]/g, ' ').replace(/\s+/g, ' ');
  const numericMatch = normalized.match(/^(?:YEAR\s*)?(\d+)(ST|ND|RD|TH)?(?:\s*YEAR)?$/);
  if (numericMatch) {
    const year = Number(numericMatch[1]);
    if (!Number.isSafeInteger(year) || year < 1) return undefined;
    const suffix = numericMatch[2];
    const expectedSuffix = year % 100 >= 11 && year % 100 <= 13
      ? 'TH'
      : ({ 1: 'ST', 2: 'ND', 3: 'RD' } as Record<number, string>)[year % 10] || 'TH';
    return !suffix || suffix === expectedSuffix ? year : undefined;
  }

  const romanMatch = normalized.match(/^(?:YEAR\s*)?([IVXLCDM]+)(?:\s*YEAR)?$/);
  if (!romanMatch) return undefined;
  const roman = romanMatch[1];
  const symbols: Record<string, number> = { I: 1, V: 5, X: 10, L: 50, C: 100, D: 500, M: 1000 };
  let level = 0;
  for (let index = 0; index < roman.length; index += 1) {
    const current = symbols[roman[index]];
    const next = symbols[roman[index + 1]] || 0;
    level += current < next ? -current : current;
  }
  if (level < 1 || level > 3999) return undefined;

  const values: Array<[number, string]> = [
    [1000, 'M'], [900, 'CM'], [500, 'D'], [400, 'CD'], [100, 'C'], [90, 'XC'],
    [50, 'L'], [40, 'XL'], [10, 'X'], [9, 'IX'], [5, 'V'], [4, 'IV'], [1, 'I'],
  ];
  let remaining = level;
  let canonical = '';
  for (const [amount, symbol] of values) {
    while (remaining >= amount) {
      canonical += symbol;
      remaining -= amount;
    }
  }
  return canonical === roman ? level : undefined;
}
