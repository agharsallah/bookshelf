/**
 * Deep read: ask for the paper's PDF and follow the `paper_fetch` job until the paper is
 * on the shelf. A job already under way when the page loaded is followed the same way.
 */
import { useState } from 'react';
import { ApiError } from '../../lib/api/errors';
import type { PaperShelfState, ShelfState } from '../../lib/api/types/discover';
import { deepRead, type DiscoverApi } from '../../lib/discover/api';
import { shortError } from '../../lib/discover/run';
import { useJobStream } from '../../lib/hooks/useJobStream';
import { describeJob } from '../../lib/jobs/progress';
import { problemOf } from '../../lib/api/problem';
import { fetchedDocument } from '../papers/next/candidates';

export interface Shelf {
  state: ShelfState;
  /** The paper's page here, once it has one. */
  href: string | null;
  /** How the download is doing. */
  note: string | null;
  error: string | null;
  start: () => Promise<void>;
}

/** The document a 409 names: the paper was on the shelf already. */
function alreadyThere(problem: unknown): string | null {
  if (!(problem instanceof ApiError) || problem.status !== 409) return null;
  const slug = problem.details[0]?.slug;
  return typeof slug === 'string' ? slug : null;
}

export function useShelf(paperId: string, initial: PaperShelfState, api: Pick<DiscoverApi, 'post'>): Shelf {
  const [known, setKnown] = useState(initial);
  const [sending, setSending] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const { jobs, queue, track } = useJobStream({ enabled: known.state === 'adding' });
  const job = known.job_id ? jobs[known.job_id] : undefined;

  const start = async () => {
    if (state === 'adding') return;
    setSending(true);
    setRefusal(null);
    try {
      const accepted = await deepRead(api, paperId);
      track(accepted);
      setKnown({ state: 'adding', document_slug: null, job_id: accepted.id });
    } catch (problem) {
      const slug = alreadyThere(problem);
      if (slug) setKnown({ state: 'on_shelf', document_slug: slug, job_id: null });
      else setRefusal(problemOf(problem).message);
    } finally {
      setSending(false);
    }
  };

  const adding = known.state === 'adding' && !sending;
  const documentRef = adding && job?.state === 'done' ? fetchedDocument(job.result) : known.document_slug;
  const state: ShelfState = sending
    ? 'adding'
    : adding && job?.state === 'done'
      ? 'on_shelf'
      : adding && (job?.state === 'failed' || job?.state === 'skipped')
        ? 'failed'
        : known.state;

  return {
    state,
    href: state === 'on_shelf' && documentRef ? `/documents/${encodeURIComponent(documentRef)}/paper` : null,
    note: state !== 'adding' ? null : sending || !job ? 'Asking for the PDF' : describeJob(job, Date.now(), queue).text,
    error: refusal ?? (state !== 'failed' ? null : job?.error ? shortError(job.error) : 'The PDF could not be added.'),
    start,
  };
}
