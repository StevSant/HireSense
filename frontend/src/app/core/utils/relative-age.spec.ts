import { relativeAge } from './relative-age';

const daysAgo = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();

describe('relativeAge', () => {
  it.each([
    [0, 'today'],
    [1, 'yesterday'],
    [12, '12 days ago'],
    [75, '2 months ago'],
    [400, 'last year'],
  ])('describes a date %i days back', (days, expected) => {
    expect(relativeAge(daysAgo(days))).toBe(expected);
  });

  it('is empty without a usable date', () => {
    expect(relativeAge(null)).toBe('');
    expect(relativeAge('soon')).toBe('');
  });
});
