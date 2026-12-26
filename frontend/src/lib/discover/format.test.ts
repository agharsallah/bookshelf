import { describe, expect, it } from 'vitest';
import { externalUrl, longDay, nextRunText, placeLine, runName, signalFacts } from './format';
import { paper } from './fixtures';

describe('externalUrl', () => {
  it('links web pages only', () => {
    expect(externalUrl('https://arxiv.org/abs/1')).toBe('https://arxiv.org/abs/1');
    expect(externalUrl('http://x.org')).toBe('http://x.org/');
    for (const bad of ['javascript:alert(1)', 'data:text/html,x', '//x.org', 'x', '', null]) expect(externalUrl(bad)).toBeNull();
  });
});

describe('dates', () => {
  it('names days without shifting them by a time zone', () => {
    expect(longDay('2026-12-01')).toBe('1 December 2026');
    expect(longDay('soon')).toBe('soon');
    expect(runName({ run_date: '2026-12-23', sequence: 0 })).toBe('Digest of Wednesday 23 December');
    expect(runName({ run_date: '2026-12-23', sequence: 2 })).toBe('More papers (2), Wednesday 23 December');
  });

  it('says when the next digest comes', () => {
    const now = new Date(2026, 11, 23, 9, 0);
    const at = (d: number, h: number) => new Date(2026, 11, d, h).toISOString();
    expect(nextRunText(at(23, 18), now)).toBe('The next digest comes today at 18:00.');
    expect(nextRunText(at(24, 7), now)).toBe('The next digest comes tomorrow at 07:00.');
    expect(nextRunText(now.toISOString(), now)).toBe('The next digest is due now.');
    expect(nextRunText(null, now)).toBeNull();
  });
});

describe('a paper’s facts', () => {
  it('puts the venue before the date, and copes without one', () => {
    expect(placeLine(paper({ venue: 'NeurIPS', peer_reviewed: true }))).toBe('NeurIPS (peer reviewed), 22 December 2026');
    expect(placeLine(paper())).toBe('22 December 2026');
  });

  it('says only the numbers that are known', () => {
    expect(signalFacts(paper().signals)).toEqual([]);
    expect(signalFacts({ upvotes: 1, stars: 1200, citations: 1234, citations_per_month: 56.5, citation_percentile: 0.973 })).toEqual([
      '1,234 citations',
      '56.5 a month',
      'cited more than 97% of similar papers',
      '1 upvote on Hugging Face',
      '1,200 GitHub stars',
    ]);
  });

  it('never claims to beat every paper', () => {
    expect(signalFacts({ ...paper().signals, citation_percentile: 1 })).toEqual(['cited more than 99% of similar papers']);
  });
});
