import { priorApplicationLabel } from './prior-application-label';

describe('priorApplicationLabel', () => {
  it('shows the day it was sent and how it ended', () => {
    expect(
      priorApplicationLabel({
        title: 'Python Developer',
        status: 'rejected',
        applied_at: '2026-08-23T12:00:00Z',
      }),
    ).toBe('Applied Aug 23, 2026 · rejected');
  });

  it('leaves the outcome out while the company has not answered', () => {
    expect(
      priorApplicationLabel({
        title: 'Dev',
        status: 'applied',
        applied_at: '2026-11-10T12:00:00Z',
      }),
    ).toBe('Applied Nov 10, 2026');
  });

  it('does not invent a date', () => {
    expect(priorApplicationLabel({ title: 'Dev', status: 'applied', applied_at: null })).toBe(
      'Applied before',
    );
  });
});
