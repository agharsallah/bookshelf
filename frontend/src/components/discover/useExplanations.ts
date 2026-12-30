/**
 * The explanations of one paper: the ones that exist, read when first needed, and the ones
 * being made, each followed until it can be opened.
 */
import { useState } from 'react';
import type { DiscoveryPaper, ExplanationKind, ExplanationRef } from '../../lib/api/types/discover';
import type { Explanation } from '../../lib/api/types/discoverLearning';
import type { DiscoverApi } from '../../lib/discover/api';
import { askExplanation, listExplanations } from '../../lib/discover/learn';
import { problemOf } from '../../lib/api/problem';
import { useJobRun, type JobRun } from './useJobRun';

export function useExplanations(paper: Pick<DiscoveryPaper, 'id' | 'explanations'>, api: Pick<DiscoverApi, 'get' | 'post'>, onMade?: () => void) {
  const [refs, setRefs] = useState<readonly ExplanationRef[]>(paper.explanations);
  const [loaded, setLoaded] = useState<Record<string, Explanation>>({});
  const [open, setOpen] = useState<string | null>(null);

  const read = async (id: string) => {
    try {
      const all = await listExplanations(api, paper.id);
      setLoaded(Object.fromEntries(all.map((e) => [e.id, e])));
      setRefs(all);
      setOpen(id);
      run.setError(null);
    } catch (problem) {
      run.setError(`Could not open it: ${problemOf(problem).message}`);
    }
  };

  const run: JobRun<ExplanationKind> = useJobRun<ExplanationKind>(async (job) => {
    const made = job.result?.explanation_id;
    if (typeof made !== 'string') {
      run.setError('It could not be made.');
      return;
    }
    await read(made);
    onMade?.();
  });

  /** True when it was accepted. */
  const ask = (kind: ExplanationKind, question?: string) => run.start(kind, () => askExplanation(api, paper.id, kind, question));

  const toggle = (id: string) => {
    if (open === id) setOpen(null);
    else if (loaded[id]) setOpen(id);
    else void read(id);
  };

  return {
    refs,
    shown: open ? (loaded[open] ?? null) : null,
    toggle,
    ask,
    pending: run.pending,
    /** How the one being made is doing. */
    progress: run.progress,
    error: run.error,
  };
}
