/**
 * "Something wrong?": say what a text got wrong. It is then left out of answers, and the model
 * is told when it writes the text again (docs/QUALITY.md).
 */
import { useId, useState, type FormEvent } from 'react';
import { REPORT_PROBLEMS, type ReportProblem, type ReportRef } from '../../lib/api/types/discover';
import { problemOf } from '../../lib/api/problem';
import styles from './ReportBox.module.css';

const PROBLEMS: Record<ReportProblem, { choice: string; said: string }> = {
  wrong: { choice: 'Something is wrong', said: 'You marked this as wrong' },
  unclear: { choice: 'I do not understand it', said: 'You marked this as hard to understand' },
  missing: { choice: 'It leaves out something important', said: 'You said this leaves something out' },
};

type Marked = Pick<ReportRef, 'problem' | 'note'>;

export interface ReportBoxProps {
  /** Names the text for a screen reader: "the overview". */
  what: string;
  report: Marked | null;
  /** Both reject with what went wrong. */
  onReport: (report: Marked) => Promise<void>;
  onTakeBack: () => Promise<void>;
  /** Without it, the text cannot be written again. */
  onAgain?: () => void;
  /** Something is being written for this paper already. */
  busy?: boolean;
}

export function ReportBox({ what, report, onReport, onTakeBack, onAgain, busy = false }: ReportBoxProps) {
  const name = useId();
  const [open, setOpen] = useState(false);
  const [problem, setProblem] = useState<ReportProblem>('wrong');
  const [note, setNote] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const send = async (request: () => Promise<void>) => {
    if (sending) return;
    setSending(true);
    setError(null);
    try {
      await request();
      setOpen(false);
      setNote('');
    } catch (failure) {
      setError(`Could not save that: ${problemOf(failure).message}`);
    } finally {
      setSending(false);
    }
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void send(() => onReport({ problem, note: note.trim() }));
  };
  const failure = error ? (
    <p className={styles.error} role="alert">
      {error}
    </p>
  ) : null;

  if (report) {
    return (
      <div className={styles.marked} role="group" aria-label={`Your report on ${what}`}>
        <p>
          {PROBLEMS[report.problem].said}
          {report.note ? `: “${report.note}”.` : '.'} It is not used to answer your questions.
        </p>
        <div className={styles.actions}>
          {onAgain ? (
            <button type="button" className="btn" data-demo-off aria-disabled={busy || undefined} onClick={onAgain}>
              Write it again
            </button>
          ) : null}
          <button type="button" className="btn btn-quiet" data-demo-off aria-disabled={sending || undefined} onClick={() => void send(onTakeBack)}>
            It is fine after all
          </button>
        </div>
        {failure}
      </div>
    );
  }
  if (!open) {
    return (
      <button type="button" className={styles.open} data-demo-off aria-label={`Something wrong in ${what}?`} onClick={() => setOpen(true)}>
        Something wrong?
      </button>
    );
  }
  return (
    <form className={styles.form} aria-label={`What is wrong with ${what}`} onSubmit={submit}>
      <fieldset>
        <legend className="visually-hidden">What is wrong</legend>
        {REPORT_PROBLEMS.map((key) => (
          <label key={key}>
            <input type="radio" name={name} value={key} checked={problem === key} autoFocus={key === 'wrong'} onChange={() => setProblem(key)} />
            {PROBLEMS[key].choice}
          </label>
        ))}
      </fieldset>
      <label className={styles.note}>
        In your words, if you can
        <textarea rows={2} maxLength={1000} value={note} placeholder="e.g. The paper says 28%, not 82%" onChange={(event) => setNote(event.target.value)} />
      </label>
      <div className={styles.actions}>
        <button type="submit" className="btn btn-primary" data-demo-off aria-disabled={sending || undefined}>
          {sending ? 'Saving…' : 'Mark it'}
        </button>
        <button type="button" className="btn btn-quiet" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
      {failure}
    </form>
  );
}
