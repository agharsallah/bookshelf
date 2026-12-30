/**
 * The cited answer, as it streams: the stage it is at, then the answer set with
 * its cites and sources (`AnswerBody`). A finished one can be saved.
 */
import { useState } from 'react';
import { problemOf } from '../../lib/api/problem';
import { Problem } from '../common/Problem';
import { browserApi, type ApiClient } from '../../lib/api/client';
import type { AnswerPayload, AnswerStage } from '../../lib/api/types/search';
import { AnswerBody } from './AnswerBody';
import type { AnswerState } from '../../lib/search/answer';
import { saveAnswer, savedAnswerHref } from './saved';
import styles from './Answer.module.css';

const STAGES: { stage: AnswerStage; label: string }[] = [
  { stage: 'routing', label: 'Reading the question' },
  { stage: 'searching', label: 'Finding passages' },
  { stage: 'writing', label: 'Writing the answer' },
];

export interface AnswerPanelProps {
  state: Exclude<AnswerState, { phase: 'idle' }>;
  onCancel: () => void;
  onRetry: () => void;
  onClose: () => void;
  api?: Pick<ApiClient, 'post'>;
}

function Progress({ stage, message }: { stage: AnswerStage | null; message: string | null }) {
  const at = stage ? STAGES.findIndex((s) => s.stage === stage) : -1;
  return (
    <div className={styles.progress}>
      <ol className={styles.stages} aria-hidden="true">
        {STAGES.map((s, i) => (
          <li key={s.stage} data-state={i < at ? 'done' : i === at ? 'now' : 'later'}>
            {s.label}
          </li>
        ))}
      </ol>
      <p className={styles.status} role="status">
        {message ?? 'Opening the question…'}
      </p>
    </div>
  );
}

/** Keep the answer: it is found again by later searches. */
function SaveButton({ question, answer, api }: { question: string; answer: AnswerPayload; api: Pick<ApiClient, 'post'> }) {
  const [saved, setSaved] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      setSaved((await saveAnswer(api, question, answer)).id);
    } catch (problem) {
      setError(`Could not save it: ${problemOf(problem).message}`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <span className={styles.save} role="status">
      {error}
      {saved ? (
        <a className={styles.link} href={savedAnswerHref(saved)}>
          Saved
        </a>
      ) : (
        <button type="button" className={styles.button} data-demo-off aria-disabled={busy || undefined} onClick={() => void save()}>
          Save
        </button>
      )}
    </span>
  );
}

function Answer({ state }: { state: Extract<AnswerState, { phase: 'done' }> }) {
  const { dropped_cites } = state.answer;
  return (
    <>
      <AnswerBody answer={state.answer} />
      {dropped_cites.length > 0 ? (
        <p className={styles.note}>
          {dropped_cites.length === 1 ? 'One citation' : `${dropped_cites.length} citations`} pointed outside the passages the answer
          was given and {dropped_cites.length === 1 ? 'was' : 'were'} removed.
        </p>
      ) : null}
    </>
  );
}

export function AnswerPanel({ state, onCancel, onRetry, onClose, api = browserApi }: AnswerPanelProps) {
  const streaming = state.phase === 'streaming';
  return (
    <section className={styles.panel} aria-label="Answer" aria-busy={streaming}>
      <header className={styles.head}>
        <h2 className={styles.question}>{state.question}</h2>
        <div className={styles.actions}>
          {state.phase === 'done' ? <SaveButton question={state.question} answer={state.answer} api={api} /> : null}
          {streaming ? (
            <button type="button" className={styles.button} onClick={onCancel}>
              Stop
            </button>
          ) : (
            <button type="button" className={styles.quiet} onClick={onClose} aria-label="Close the answer">
              Close
            </button>
          )}
        </div>
      </header>

      {state.phase === 'streaming' ? <Progress stage={state.status?.stage ?? null} message={state.status?.message ?? null} /> : null}
      {state.phase === 'done' ? <Answer state={state} /> : null}
      {state.phase === 'cancelled' ? (
        <p className={styles.note}>
          Stopped.{' '}
          <button type="button" className={styles.link} onClick={onRetry}>
            Ask again
          </button>
        </p>
      ) : null}
      {state.phase === 'error' ? (
        <div className={styles.error}>
          <Problem
            inline
            title={state.error.code === 'no_evidence' ? 'Nothing in the library answers this yet.' : 'The answer could not be written.'}
            problem={{ message: state.error.message, code: state.error.code, requestId: state.error.requestId, status: 0 }}
          />
          <button type="button" className={styles.link} onClick={onRetry}>
            Ask again
          </button>
        </div>
      ) : null}
    </section>
  );
}
