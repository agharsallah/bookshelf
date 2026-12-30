/**
 * Changes to your interests, suggested from what you saved, dismissed and rated: ask for
 * them, read each with its reason, then accept or drop them all. Nothing changes until
 * you accept.
 */
import { useEffect, useEffectEvent, useState } from 'react';
import type { InterestsProposal, InterestsPublic } from '../../lib/api/types/discover';
import type { JobPublic } from '../../lib/api/types/jobs';
import { acceptProposal, dropProposal, getInterests, tuneInterests, type DiscoverApi } from '../../lib/discover/api';
import { shortError } from '../../lib/discover/run';
import { problemOf } from '../../lib/api/problem';
import { useJobRun } from '../papers/useJobRun';
import styles from './Interests.module.css';

export interface SuggestionsProps {
  proposal: InterestsProposal | null;
  /** The form has changes that accepting would overwrite. */
  blocked: boolean;
  tuning: JobPublic | null;
  api: DiscoverApi;
  onProposal: (proposal: InterestsProposal | null) => void;
  onAccepted: (now: InterestsPublic) => void;
}

export function Suggestions({ proposal, blocked, tuning, api, onProposal, onAccepted }: SuggestionsProps) {
  const run = useJobRun(() => tuneInterests(api), tuning);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const finishedJob = run.finished ? run.job?.id : undefined;

  const loadProposal = useEffectEvent(async () => {
    try {
      const { proposal: found } = await getInterests(api);
      onProposal(found);
      const outdated = typeof run.job?.result?.skipped === 'string';
      if (outdated) setNote('Your interests changed while it looked. Ask again to have it look at the new ones.');
    } catch (problem) {
      setError(`The suggestions could not be loaded: ${problemOf(problem).message}`);
    }
  });
  useEffect(() => {
    if (finishedJob) void loadProposal();
  }, [finishedJob]);

  const act = async (failed: string, work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await work();
    } catch (problem) {
      setError(`${failed}: ${problemOf(problem).message}`);
    } finally {
      setBusy(false);
    }
  };
  const accept = () => act('Could not apply them', async () => onAccepted(await acceptProposal(api)));
  const remove = (failed: string, done: string | null) =>
    act(failed, async () => {
      await dropProposal(api);
      onProposal(null);
      setNote(done);
    });
  const ask = () => {
    setNote(null);
    setError(null);
    void run.start();
  };

  const failure = error ?? (run.error ? `Could not ask for suggestions: ${run.error}` : run.progress?.phase === 'failed' ? shortError(run.job?.error) : null);
  return (
    <section className={styles.suggestions} aria-labelledby="suggestions-title">
      <h2 id="suggestions-title">Suggested changes</h2>
      {proposal && proposal.changes.length > 0 ? (
        <>
          <ul className={styles.changes}>
            {proposal.changes.map((c, i) => (
              <li key={i}>
                <strong>{c.change}</strong>
                <span>{c.because}</span>
              </li>
            ))}
          </ul>
          <div className={styles.addRow}>
            <button type="button" className="btn btn-primary" data-demo-off disabled={busy || blocked} onClick={() => void accept()}>
              Accept
            </button>
            <button type="button" className="btn" data-demo-off disabled={busy} onClick={() => void remove('Could not drop them', 'Dropped. Your interests stay as they are.')}>
              Drop
            </button>
          </div>
          {blocked ? <p className={styles.hint}>Undo your own changes above to accept these. Saving yours drops these.</p> : null}
        </>
      ) : proposal ? (
        <>
          <p>Your interests fit your feedback: nothing needs changing.</p>
          <div>
            <button type="button" className="btn" data-demo-off disabled={busy} onClick={() => void remove('Could not close it', null)}>
              Close
            </button>
          </div>
        </>
      ) : (
        <>
          <p className={styles.hint}>What you save, dismiss and rate says what you like. Nothing changes until you accept it.</p>
          <div>
            <button type="button" className="btn" data-demo-off disabled={run.live} aria-busy={run.live || undefined} onClick={ask}>
              Suggest changes from my feedback
            </button>
          </div>
        </>
      )}
      <div role="status" className={styles.hint}>
        {run.live ? <p>Looking at your feedback. {run.progress?.text}</p> : null}
        {note ? <p>{note}</p> : null}
        {failure ? <p className={styles.error}>{failure}</p> : null}
      </div>
    </section>
  );
}
