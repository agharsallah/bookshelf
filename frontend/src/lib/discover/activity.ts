/**
 * What a run is doing, in words and numbers: the step it is at, how far it is and how long
 * that may still take, what it searched and what it left out.
 */
import type { ActivityKey, RunActivity } from '../api/types/discover';
import { plural } from './format';

const STEPS: Record<ActivityKey, { text: string; unit?: string }> = {
  arxiv: { text: 'Asking arXiv what came out' },
  huggingface: { text: 'Asking Hugging Face what people recommend', unit: 'days' },
  openalex: { text: 'Asking OpenAlex which papers are cited most', unit: 'searches' },
  storing: { text: 'Merging what the sources found' },
  filtering: { text: 'Leaving out what does not fit' },
  comparing: { text: 'Comparing abstracts with your topics', unit: 'abstracts' },
  grading: { text: 'Grading the best abstracts', unit: 'abstracts' },
  choosing: { text: 'Choosing the papers' },
  reading: { text: 'Reading the chosen papers in full', unit: 'papers' },
  connecting: { text: 'Comparing them with what you know', unit: 'papers' },
  digest: { text: 'Writing the digest' },
  news: { text: 'Reading the industry news' },
};

export interface StepView {
  text: string;
  detail: string | null;
  /** Both null when the step cannot be counted. */
  done: number | null;
  total: number | null;
  /** "1,216 of 2,000 abstracts". */
  count: string | null;
  /** "About 4 min left", once there is a pace to judge by. */
  left: string | null;
}

const number = (n: number) => n.toLocaleString('en');

export function stepView(activity: RunActivity | null, now: number): StepView | null {
  const step = activity?.step;
  if (!step) return null;
  const known = STEPS[step.key];
  const counted = step.total !== null && step.total > 0 && known?.unit !== undefined;
  return {
    text: known?.text ?? 'Working',
    detail: step.detail,
    done: counted ? Math.min(step.done, step.total ?? 0) : null,
    total: counted ? step.total : null,
    count: counted ? `${number(Math.min(step.done, step.total ?? 0))} of ${number(step.total ?? 0)} ${known.unit}` : null,
    left: counted ? timeLeft(step, now) : null,
  };
}

/** From the pace since the step started, leaving out what was done before it did. */
export function timeLeft(step: NonNullable<RunActivity['step']>, now: number): string | null {
  const made = step.done - step.base;
  const spent = now - Date.parse(step.started_at);
  const rest = (step.total ?? 0) - step.done;
  if (made <= 0 || rest <= 0 || !(spent >= 5000)) return null;
  const seconds = ((spent / made) * rest) / 1000;
  if (seconds < 50) return 'Less than a minute left';
  return `About ${plural(Math.max(1, Math.round(seconds / 60)), 'minute')} left`;
}

/** "Started 4 min ago". */
export function startedText(at: string, now: number): string {
  const minutes = Math.floor((now - Date.parse(at)) / 60_000);
  if (!(minutes >= 1)) return 'Started just now';
  return minutes < 60 ? `Started ${minutes} min ago` : `Started ${Math.floor(minutes / 60)} h ${minutes % 60} min ago`;
}

const QUIET_MS = 90_000;

/** A run that has said nothing for a while: how long, so a slow answer does not look like a stop. */
export function quietText(activity: RunActivity | null, now: number): string | null {
  const quiet = activity ? now - Date.parse(activity.updated_at) : 0;
  if (!(quiet >= QUIET_MS)) return null;
  const minutes = Math.floor(quiet / 60_000);
  return `Nothing new for ${plural(minutes, 'minute')}. A long paper can take a few; if this goes on, look at the pipeline page.`;
}

const SOURCE_NAMES: Record<string, string> = { arxiv: 'arXiv', huggingface: 'Hugging Face', openalex: 'OpenAlex' };

export interface SearchRow {
  source: string;
  query: string;
  result: string;
  ok: boolean;
}

export function searchRows(activity: RunActivity | null): SearchRow[] {
  return (activity?.searches ?? []).map((s) => ({
    source: SOURCE_NAMES[s.source] ?? s.source,
    query: s.query,
    ok: s.ok,
    result: !s.ok ? 'Could not be read' : s.found === null ? 'Up to date' : plural(s.found, 'paper'),
  }));
}

const READING: Record<RunActivity['reading'][number]['state'], string> = {
  waiting: 'Next',
  reading: 'Reading',
  done: 'Read',
  failed: 'No summary',
};
export const readingWord = (state: RunActivity['reading'][number]['state']) => READING[state];
