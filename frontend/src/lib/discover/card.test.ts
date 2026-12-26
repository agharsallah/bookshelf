import { describe, expect, it } from 'vitest';
import { canDeepRead, foundItems, pickItems, savedItems, withFeedback } from './card';
import { paper, pick } from './fixtures';
import { points, scoreParts, scoreText } from './score';

describe('pickItems', () => {
  it('numbers the picks in the order they were chosen, with their marks', () => {
    const items = pickItems([
      pick({ position: 4, track: 'proven', paper: paper({ id: 'b', is_survey: true }) }),
      pick({ position: 1, wildcard: true, paper: paper({ id: 'a' }) }),
    ]);
    expect(items.map((i) => [i.paper.id, i.rank, i.marks.map((m) => m.label)])).toEqual([
      ['a', 1, ['New', 'Outside your topics']],
      ['b', 2, ['Proven', 'Survey']],
    ]);
  });
});

describe('savedItems', () => {
  it('links a paper to its place in the digest that showed it', () => {
    const [seen, unseen] = savedItems([paper({ delivered_on: '2026-12-20', delivered_run_id: 'r9' }), paper()]);
    expect(seen?.delivered).toEqual({ label: 'In the digest of 20 December 2026', href: '/discover/runs/r9#paper-p1' });
    expect(unseen?.delivered).toBeNull();
  });
});

describe('withFeedback', () => {
  it('keeps dismissing and wanting it apart, as the API does', () => {
    expect(withFeedback(['save', 'more_like_this'], 'dismiss', true)).toEqual(['dismiss']);
    expect(withFeedback(['dismiss'], 'save', true)).toEqual(['save']);
    expect(withFeedback(['save'], 'more_like_this', true)).toEqual(['save', 'more_like_this']);
    expect(withFeedback(['save', 'more_like_this'], 'save', false)).toEqual(['more_like_this']);
  });
});

it('deep read needs a PDF from somewhere', () => {
  expect([canDeepRead({ arxiv_id: '1', pdf_url: null }), canDeepRead({ arxiv_id: null, pdf_url: 'x' }), canDeepRead({ arxiv_id: null, pdf_url: null })]).toEqual([true, true, false]);
});

it('reads a score and its parts as points out of 100', () => {
  expect([scoreText(0.617), points(0.18), points(0.004), points(-0.03)]).toEqual(['62 of 100', '+18', '+0.4', '−3']);
});

describe('scoreParts', () => {
  it('names the parts, drops empty ones, and marks what lowers the score', () => {
    const parts = scoreParts({ affinity: -0.5, interest: 1, venue: 0, new_part: 0.25 }, 1);
    expect(parts.map((p) => [p.name, p.length, p.lowers])).toEqual([
      ['Your interests', 1, false],
      ['Papers you liked', 0.5, true],
      ['new part', 0.25, false],
    ]);
  });
});

it('says so when only the meaning of a search found a paper', () => {
  const marks = foundItems([
    { paper: paper({ id: 'a' }), match: 'both' },
    { paper: paper({ id: 'b' }), match: 'meaning' },
  ]).map((item) => item.marks.map((m) => m.label));
  expect(marks[0]).not.toContain('Close in meaning');
  expect(marks[1]).toContain('Close in meaning');
});
