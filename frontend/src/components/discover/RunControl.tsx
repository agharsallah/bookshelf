/**
 * Asking for papers (island): "Find more" while nothing runs, what it is doing while a run
 * is under way (RunProgressPanel), and the error with a way to try again when it failed. When a
 * run ends, the page loads again with what it found.
 */
import { useEffect, useEffectEvent, useState } from 'react';
import { navigate } from 'astro:transitions/client';
import { browserApi } from '../../lib/api/client';
import type { RunProgress } from '../../lib/api/types/discover';
import { startRun, type DiscoverApi } from '../../lib/discover/api';
import { longDay, plural } from '../../lib/discover/format';
import { isLive, runHref, runView } from '../../lib/discover/run';
import { useJobStream } from '../../lib/hooks/useJobStream';
import { problemOf } from '../../lib/api/problem';
import { RunProgressPanel } from './RunProgressPanel';
import { useRunProgress } from './useRunProgress';
import styles from './Discover.module.css';

export interface RunControlProps {
  /** A run newer than the digest on the page: in progress, failed, or without picks. */
  live: RunProgress | null;
  /** The button while nothing runs. */
  label?: string;
  api?: Pick<DiscoverApi, 'get' | 'post'>;
  onFinished?: () => void;
}

const showNewDigest = () => void navigate(location.pathname + location.search, { history: 'replace' });

export function RunControl({ live, label = 'Find more', api = browserApi, onFinished = showNewDigest }: RunControlProps) {
  const { run, setRun, now } = useRunProgress(api, live);
  const [sending, setSending] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const { jobs, queue } = useJobStream({ enabled: isLive(run) });
  const view = runView(run, jobs, queue, now);
  const { phase } = view;

  const finish = useEffectEvent(onFinished);
  useEffect(() => {
    if (phase === 'finished') finish();
  }, [phase]);

  const start = async () => {
    setSending(true);
    setRefusal(null);
    try {
      setRun(await startRun(api));
    } catch (problem) {
      setRefusal(problemOf(problem).message);
    } finally {
      setSending(false);
    }
  };

  const button = (text: string) => (
    <button type="button" className="btn btn-primary" data-demo-off disabled={sending} aria-busy={sending || undefined} onClick={() => void start()}>
      {sending ? 'Starting…' : text}
    </button>
  );

  return (
    <div className={styles.run} data-phase={phase}>
      {view.phase === 'live' && run ? <RunProgressPanel run={run} stage={view.stage} note={view.note} now={now} /> : null}
      <div className={styles.runStatus} role="status">
        {phase === 'finished' ? <p className={styles.runTitle}>Done. Loading your papers…</p> : null}
        {view.phase === 'failed' ? (
          <>
            <p className={styles.runTitle}>The search for papers stopped before it was done</p>
            <p className={styles.runError}>{view.error}</p>
          </>
        ) : null}
        {phase === 'empty' && run ? (
          <>
            <p className={styles.runTitle}>Nothing new was good enough on {longDay(run.run_date)}</p>
            <p className={styles.runNote}>
              {plural(run.counts.found, 'paper')} found, {run.counts.triaged} read closely, none picked. <a href={runHref(run.id)}>See what was considered</a>
            </p>
          </>
        ) : null}
        {refusal ? <p className={styles.runError}>Could not start it: {refusal}</p> : null}
      </div>
      {phase === 'live' || phase === 'finished' ? null : button(phase === 'failed' ? 'Try again' : phase === 'empty' ? 'Look again' : label)}
    </div>
  );
}

export default RunControl;
