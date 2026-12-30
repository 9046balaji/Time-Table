import { describe, expect, it } from 'vitest';
import { parseAcademicYearLevel } from '../academicYearLevel';

describe('parseAcademicYearLevel', () => {
  it.each([
    [8, 8],
    ['YEAR_8', 8],
    ['11th Year', 11],
    ['VIII', 8],
    ['Year IX', 9],
    ['8st', undefined],
    ['IIII', undefined],
    [0, undefined],
    [-1, undefined],
    ['Year unknown', undefined],
  ])('parses %s as %s', (value, expected) => {
    expect(parseAcademicYearLevel(value)).toBe(expected);
  });
});
