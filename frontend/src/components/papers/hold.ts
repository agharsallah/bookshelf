/**
 * Why a paper tab cannot be made yet. Offering "make it now" before the pipeline has
 * what the skill reads only queues a job that must fail, so the page says what is
 * missing instead (PaperHold.astro).
 */
import type { DocumentStatus } from '../../lib/api/types/documents';
import type { PaperTab } from './tabs';

/** `outline`: the guessed sections wait for a person, nothing runs until then ·
 * `distilling`: the sections it is written from are on their way ·
 * `stopped`: they are missing and nothing is queued to make them. */
export type Hold = 'outline' | 'distilling' | 'stopped';

export interface PaperProgress {
  status: DocumentStatus;
  /** At least one section has a distillation. */
  distilled: boolean;
  /** A job of this paper is queued or running. */
  live: boolean;
}

export function holdOf(tab: Pick<PaperTab, 'fromDistillations'>, { status, distilled, live }: PaperProgress): Hold | null {
  if (status === 'needs_review') return 'outline';
  if (!tab.fromDistillations || distilled) return null;
  return live ? 'distilling' : 'stopped';
}
