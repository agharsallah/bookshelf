/** What you can do with a paper: read it in depth, save it, ask for more like it, dismiss it. */
import type { DiscoveryPaper } from '../../lib/api/types/discover';
import { canDeepRead } from '../../lib/discover/card';
import next from '../papers/next/Next.module.css';
import styles from './Discover.module.css';
import type { useFeedback } from './useFeedback';
import type { Shelf } from './useShelf';

export interface PaperActionsProps {
  paper: DiscoveryPaper;
  feedback: ReturnType<typeof useFeedback>;
  shelf: Shelf;
  /** The page is a record: "Dismiss" stays pressed instead of folding the paper. */
  keepDismissed: boolean;
  /** The paper was just brought back, so its "Dismiss" takes the focus "Undo" had. */
  focusDismiss: boolean;
  onDismiss: (on: boolean) => void;
}

export function PaperActions({ paper, feedback, shelf, keepDismissed, focusDismiss, onDismiss }: PaperActionsProps) {
  const dismissed = feedback.has('dismiss');
  const toggle = (kind: 'save' | 'more_like_this', off: string, on: string) => (
    <button type="button" className={`btn ${styles.action} ${styles.toggle}`} data-demo-off aria-pressed={feedback.has(kind)} aria-disabled={feedback.busy || undefined} onClick={() => void feedback.set(kind, !feedback.has(kind))}>
      {feedback.has(kind) ? <span aria-hidden="true">✓</span> : null}
      {feedback.has(kind) ? on : off}
    </button>
  );
  return (
    <>
      {shelf.state === 'on_shelf' ? (
        shelf.href ? (
          <a className="btn btn-primary" href={shelf.href}>
            Open the paper
          </a>
        ) : (
          <span className={next.state}>On your shelf</span>
        )
      ) : canDeepRead(paper) ? (
        <button type="button" className={`btn btn-primary ${styles.action}`} data-demo-off aria-disabled={shelf.state === 'adding' || undefined} aria-busy={shelf.state === 'adding' || undefined} onClick={() => void shelf.start()}>
          {shelf.state === 'adding' ? 'Adding…' : shelf.state === 'failed' ? 'Retry deep read' : 'Deep read'}
        </button>
      ) : (
        <span className={next.status}>No open PDF, so no deep read</span>
      )}
      {toggle('save', 'Save', 'Saved')}
      {toggle('more_like_this', 'More like this', 'More like this')}
      <button
        type="button"
        className={`btn btn-quiet ${styles.action}`}
        data-demo-off
        autoFocus={focusDismiss}
        aria-pressed={keepDismissed ? dismissed : undefined}
        aria-disabled={feedback.busy || undefined}
        onClick={() => onDismiss(!dismissed)}
      >
        {dismissed ? 'Dismissed' : 'Dismiss'}
      </button>
      <span className={next.status} aria-live="polite">
        {shelf.note}
        {shelf.error ? <span className={next.error}>{shelf.error}</span> : null}
        {feedback.error ? <span className={next.error}>{feedback.error}</span> : null}
      </span>
    </>
  );
}
