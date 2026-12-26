/**
 * One paper as every Discover list shows it. A pick, a ranked paper and a saved paper
 * become the same `CardItem`, so there is a single card component.
 */
import type { DiscoveryPaper, FeedbackKind, Pick, ProvenPaper } from '../api/types/discover';
import type { FoundPaper } from '../api/types/discoverLearning';
import { runHref } from './run';
import { longDay } from './format';

export type MarkTone = 'new' | 'proven' | 'outside' | 'plain';

export interface Mark {
  label: string;
  hint: string;
  tone: MarkTone;
}

export interface CardItem {
  paper: DiscoveryPaper;
  /** The number beside it, when the order means something. */
  rank: number | null;
  marks: Mark[];
  why: string[];
  score: number | null;
  scoreParts: Record<string, number>;
  /** The digest that showed it, for the lists that are not a digest. */
  delivered: { label: string; href: string } | null;
}

const NEW: Mark = { label: 'New', hint: 'Just published', tone: 'new' };
const PROVEN: Mark = { label: 'Proven', hint: 'Well cited for its age', tone: 'proven' };
const OUTSIDE: Mark = { label: 'Outside your topics', hint: 'A strong paper on something you did not ask for', tone: 'outside' };
const SURVEY: Mark = { label: 'Survey', hint: 'An overview of a field', tone: 'plain' };

const survey = (paper: DiscoveryPaper) => (paper.is_survey ? [SURVEY] : []);

export function deliveredLink(paper: DiscoveryPaper): CardItem['delivered'] {
  if (!paper.delivered_on || !paper.delivered_run_id) return null;
  return { label: `In the digest of ${longDay(paper.delivered_on)}`, href: `${runHref(paper.delivered_run_id)}#${paperAnchor(paper.id)}` };
}

/** A digest's picks, in the order they were chosen, numbered from 1. */
export function pickItems(picks: readonly Pick[]): CardItem[] {
  return [...picks]
    .sort((a, b) => a.position - b.position)
    .map((pick, i) => ({
      paper: pick.paper,
      rank: i + 1,
      marks: [pick.track === 'new' ? NEW : PROVEN, ...(pick.wildcard ? [OUTSIDE] : []), ...survey(pick.paper)],
      why: pick.why,
      score: pick.score,
      scoreParts: pick.score_parts,
      delivered: null,
    }));
}

export function provenItems(papers: readonly ProvenPaper[]): CardItem[] {
  return papers.map((p) => ({
    paper: p.paper,
    rank: p.rank,
    marks: survey(p.paper),
    why: [],
    score: p.score,
    scoreParts: p.score_parts,
    delivered: deliveredLink(p.paper),
  }));
}

export function savedItems(papers: readonly DiscoveryPaper[]): CardItem[] {
  return papers.map((paper) => ({ paper, rank: null, marks: survey(paper), why: [], score: null, scoreParts: {}, delivered: deliveredLink(paper) }));
}

const BY_MEANING: Mark = { label: 'Close in meaning', hint: 'It does not use your words, but it is about the same thing', tone: 'outside' };

/** Papers found again, best first; the ones only their meaning found say so. */
export function foundItems(found: readonly FoundPaper[]): CardItem[] {
  return savedItems(found.map((f) => f.paper)).map((item, i) => (found[i]?.match === 'meaning' ? { ...item, marks: [BY_MEANING, ...item.marks] } : item));
}

/** The element id of a paper's card, for links from a theme or another list. */
export const paperAnchor = (id: string) => `paper-${id}`;

/** What the feedback becomes at once, before the API answers: dismissing undoes the rest. */
export function withFeedback(current: readonly FeedbackKind[], kind: FeedbackKind, on: boolean): FeedbackKind[] {
  const rest = current.filter((k) => k !== kind);
  if (!on) return rest;
  return kind === 'dismiss' ? ['dismiss'] : [...rest.filter((k) => k !== 'dismiss'), kind];
}

/** Whether a PDF can be fetched for a deep read. */
export const canDeepRead = (paper: { arxiv_id: string | null; pdf_url: string | null }) => Boolean(paper.arxiv_id || paper.pdf_url);
