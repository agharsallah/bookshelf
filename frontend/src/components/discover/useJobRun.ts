/**
 * One job asked for from a button: sent, followed on the job stream, then settled. A failure
 * says why and leaves the button ready for another try.
 */
import { useEffect, useEffectEvent, useState } from 'react';
import type { JobPublic } from '../../lib/api/types/jobs';
import { shortError } from '../../lib/discover/run';
import { useJobStream } from '../../lib/hooks/useJobStream';
import { describeJob, type JobProgress } from '../../lib/jobs/progress';
import { problemOf } from '../../lib/api/problem';

export interface JobRun<T> {
  /** What is being made, named by whoever asked; null when nothing is. */
  pending: T | null;
  /** How it is doing. */
  progress: Pick<JobProgress, 'phase' | 'text'> | null;
  error: string | null;
  setError: (text: string | null) => void;
  /** True when it was accepted. Does nothing while another one runs. */
  start: (what: T, request: () => Promise<JobPublic>) => Promise<boolean>;
}

/** `onDone` runs before the button is free again. */
export function useJobRun<T>(onDone: (job: JobPublic, what: T) => Promise<void> | void): JobRun<T> {
  const [run, setRun] = useState<{ what: T; jobId: string | null } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { jobs, queue, track } = useJobStream({ enabled: run !== null });
  const job = run?.jobId ? jobs[run.jobId] : undefined;
  const state = job?.state;

  const settle = useEffectEvent(async () => {
    if (!job || !run) return;
    if (job.state === 'done') await onDone(job, run.what);
    else setError(job.error ? shortError(job.error) : 'It could not be made.');
    setRun(null);
  });
  useEffect(() => {
    if (state === 'done' || state === 'failed' || state === 'skipped') void settle();
  }, [state]);

  const start = async (what: T, request: () => Promise<JobPublic>): Promise<boolean> => {
    if (run) return false;
    setRun({ what, jobId: null });
    setError(null);
    try {
      const accepted = await request();
      track(accepted);
      setRun({ what, jobId: accepted.id });
      return true;
    } catch (problem) {
      setRun(null);
      setError(`Could not ask for it: ${problemOf(problem).message}`);
      return false;
    }
  };

  return {
    pending: run?.what ?? null,
    progress: run ? (job ? describeJob(job, Date.now(), queue) : { phase: 'waiting', text: 'Asking' }) : null,
    error,
    setError,
    start,
  };
}
