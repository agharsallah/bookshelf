/**
 * The parts of a Discover score in plain words (docs/DISCOVERY.md §5). The score is their
 * sum and at most 1, so it reads as points out of 100; each part's bar is its share of the
 * largest one on the page.
 */
export { leadingTerms, scoreScale } from '../../components/papers/next/score';
import type { ScoreTerm, TermInfo } from '../../components/papers/next/score';

export const SCORE_PARTS: readonly TermInfo[] = [
  { key: 'interest', name: 'Your interests', explain: 'How close it is to your topics, keywords and followed authors.' },
  { key: 'community', name: 'Attention', explain: 'Upvotes and stars, compared with papers of the same age.' },
  { key: 'citations', name: 'Citations', explain: 'How often it is cited for its age.' },
  { key: 'venue', name: 'Peer review', explain: 'It was published at a peer-reviewed venue.' },
  { key: 'code', name: 'Code', explain: 'Its code is public.' },
  { key: 'freshness', name: 'Freshness', explain: 'How recently it came out.' },
  { key: 'affinity', name: 'Papers you liked', explain: 'How close it is to papers you rated highly or saved. Papers you dismissed lower it.' },
  { key: 'triage', name: 'First read', explain: 'Grades for novelty, evidence, usefulness and clarity, from its abstract.' },
];

const KNOWN = new Map(SCORE_PARTS.map((p) => [p.key, p]));
const EPSILON = 1e-4;

/** "62 of 100". */
export const scoreText = (score: number) => `${Math.round(score * 100)} of 100`;

/** `+18`, `+0.4`, `−3` (a true minus sign): one part, in points. */
export function points(value: number): string {
  const size = Math.abs(value * 100);
  return `${value < 0 ? '−' : '+'}${size < 1 ? size.toFixed(1) : Math.round(size)}`;
}

/** The parts that moved this score, known ones first; one the page does not know keeps its name. */
export function scoreParts(parts: Record<string, number>, scale: number): ScoreTerm[] {
  const keys = [...KNOWN.keys(), ...Object.keys(parts).filter((k) => !KNOWN.has(k)).sort()];
  return keys.flatMap((key) => {
    const value = parts[key];
    if (value === undefined || !Number.isFinite(value) || Math.abs(value) < EPSILON) return [];
    const info = KNOWN.get(key) ?? { key, name: key.replace(/_/g, ' '), explain: '' };
    return [{ ...info, value, length: scale > 0 ? Math.min(1, Math.abs(value) / scale) : 0, lowers: value < 0 }];
  });
}
