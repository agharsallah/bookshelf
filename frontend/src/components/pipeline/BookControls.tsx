/**
 * A book's queue controls in its Documents row: put first, focus (only focused books run)
 * and hold (this book waits). What is offered follows where the book stands: a focused book
 * can go first or leave the focus, a held one can be released, one waiting outside a focus
 * can join it, and a free one gets all three.
 */
import { bookStanding, type BookAction, type BookLists } from './steering';
import styles from './Pipeline.module.css';

export interface BookControlsProps {
  id: string;
  title: string;
  lists: BookLists;
  disabled?: boolean;
  onAction: (action: BookAction) => void;
}

export function BookControls({ id, title, lists, disabled = false, onAction }: BookControlsProps) {
  const standing = bookStanding(lists, id);
  const first = lists.first.includes(id);
  const toggle = (pressed: boolean, label: string, text: string, action: BookAction) => (
    <button type="button" className={styles.firstToggle} aria-pressed={pressed} aria-label={label} disabled={disabled} onClick={() => onAction(action)}>
      {text}
    </button>
  );

  return (
    <span className={styles.bookControls}>
      {standing === 'held' ? toggle(true, `Release ${title}: let its jobs run`, 'On hold ✓', 'release') : null}
      {standing === 'outside' ? <span className={styles.docStatus}>waits for the focus</span> : null}
      {standing === 'focused' || standing === 'free'
        ? toggle(first, `${first ? 'Stop putting' : 'Put'} ${title} first in the queue`, first ? 'First ✓' : 'Put first', first ? 'unfirst' : 'first')
        : null}
      {standing === 'focused' ? toggle(true, `Stop focusing on ${title}`, 'Focused ✓', 'unfocus') : null}
      {standing === 'free' || standing === 'outside' ? toggle(false, `Focus on ${title}: only focused books run`, 'Focus', 'focus') : null}
      {standing === 'free' ? toggle(false, `Hold ${title}: its jobs wait`, 'Hold', 'hold') : null}
    </span>
  );
}
