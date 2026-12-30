/**
 * "Cancel all N", for a filtered queue: asks once more, then cancels the queued jobs that
 * match (`DELETE /jobs/{id}`, a few at a time) and says how it went. Jobs off the visible
 * page are included; one a worker picked up meanwhile runs on and is counted as such.
 * Changing the filters puts the question away, so a yes always means the jobs in view.
 */
import { useState } from 'react';
import type { JobPublic } from '../../lib/api/types/jobs';
import { cancelJob } from '../../lib/jobs/api';
import { ConfirmButton } from '../builds/ConfirmButton';
import { problemOf } from '../../lib/api/problem';
import { runAll } from './failures';
import type { JobApi } from './JobRows';
import styles from './Pipeline.module.css';

export interface CancelMatchingProps {
  /** Every queued job that matches the filters. */
  jobs: readonly JobPublic[];
  /** The filters as text; empty when none are set, and then nothing is offered. */
  scope: string;
  api: JobApi;
  onChanged: (job: JobPublic) => void;
}

type Run = { state: 'idle' } | { state: 'running'; settled: number; total: number } | { state: 'finished'; scope: string; text: string };

const count = (n: number) => `${n} queued ${n === 1 ? 'job' : 'jobs'}`;

export function CancelMatching({ jobs, scope, api, onChanged }: CancelMatchingProps) {
  const [run, setRun] = useState<Run>({ state: 'idle' });

  const cancelAll = async () => {
    setRun({ state: 'running', settled: 0, total: jobs.length });
    const cancel = async (job: JobPublic) => onChanged(await cancelJob(api, job.id));
    const { done, failed } = await runAll(jobs, cancel, { onSettled: (settled, total) => setRun({ state: 'running', settled, total }) });
    const refused = failed[0] ? ` ${failed.length} not cancelled: ${problemOf(failed[0].error).message}` : '';
    setRun({ state: 'finished', scope, text: `${done.length} cancelled.${refused}` });
  };

  const offered = scope !== '' && jobs.length > 0 && run.state !== 'running';
  const message = run.state === 'running' ? `Cancelling ${run.settled} of ${run.total}…` : run.state === 'finished' && run.scope === scope ? run.text : null;
  return (
    <div className={styles.cancelMatching}>
      {offered ? (
        <ConfirmButton
          key={scope}
          label={`Cancel all ${jobs.length}`}
          question={`Cancel the ${count(jobs.length)} matching the filters?`}
          confirmLabel={`Yes, cancel ${jobs.length}`}
          dismissLabel="Keep them"
          onConfirm={() => void cancelAll()}
        />
      ) : null}
      <span className={styles.muted} aria-live="polite">
        {message}
      </span>
    </div>
  );
}
