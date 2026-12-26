/**
 * A question to answer from memory before the answer shows, and the switch that brings it back
 * on a spaced schedule (docs/DISCOVERY.md §11).
 */
import type { SelfCheck } from '../../lib/api/types/discover';
import styles from './Learn.module.css';

export interface RememberSwitch {
  on: boolean;
  busy: boolean;
  set: (on: boolean) => void;
}

export function SelfCheckBox({ check, remember }: { check: SelfCheck; remember: RememberSwitch }) {
  return (
    <div className={styles.check}>
      <p className={styles.checkLabel}>Can you answer this without looking?</p>
      <p className={styles.question}>{check.question}</p>
      <div className={styles.row}>
        <details className={styles.answer}>
          <summary>Show the answer</summary>
          <p>{check.answer}</p>
        </details>
        <button
          type="button"
          className={`btn ${styles.toggle}`}
          data-demo-off
          aria-pressed={remember.on}
          aria-disabled={remember.busy || undefined}
          title="It comes back tomorrow, then less and less often as you know it"
          onClick={() => remember.set(!remember.on)}
        >
          {remember.on ? '✓ You will be asked again' : 'Ask me again later'}
        </button>
      </div>
    </div>
  );
}
