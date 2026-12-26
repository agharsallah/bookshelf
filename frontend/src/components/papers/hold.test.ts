import { describe, expect, it } from 'vitest';
import { holdOf } from './hold';
import { paperTab } from './tabs';

const card = paperTab('card')!;
const results = paperTab('results')!;

describe('holdOf', () => {
  it('holds every tab while the outline waits for a person', () => {
    const waiting = { status: 'needs_review', distilled: false, live: false } as const;
    expect(holdOf(card, waiting)).toBe('outline');
    expect(holdOf(results, waiting)).toBe('outline');
  });

  it('holds a tab written from the distillations until there is one', () => {
    expect(holdOf(card, { status: 'distilling', distilled: false, live: true })).toBe('distilling');
    expect(holdOf(card, { status: 'distilling', distilled: false, live: false })).toBe('stopped');
    expect(holdOf(card, { status: 'distilling', distilled: true, live: true })).toBeNull();
  });

  it('lets a tab written from the paper itself be made without them', () => {
    expect(holdOf(results, { status: 'distilling', distilled: false, live: false })).toBeNull();
  });
});
