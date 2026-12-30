/**
 * A failed request, said plainly: what went wrong, what to try, and the request id
 * to find it in the backend logs. Renders statically from frontmatter or inside islands.
 */
import type { ProblemInfo } from '../../lib/api/problem';
import styles from './Problem.module.css';

const UNREACHABLE = new Set(['upstream_unavailable', 'network_error']);

export interface ProblemProps {
  title: string;
  problem: ProblemInfo;
  /** Compact inline variant for forms and rows. */
  inline?: boolean;
}

export function Problem({ title, problem, inline = false }: ProblemProps) {
  const hint = UNREACHABLE.has(problem.code)
    ? 'Start the backend (cd backend && uv run fastapi dev app/main.py) and reload.'
    : null;
  return (
    <div className={inline ? `${styles.problem} ${styles.inline}` : styles.problem} role="alert">
      <p className={styles.title}>{title}</p>
      <p className={styles.message}>{problem.message}</p>
      {hint ? <p className={styles.hint}>{hint}</p> : null}
      {problem.requestId ? (
        <p className={styles.request}>
          Request <code>{problem.requestId}</code>
        </p>
      ) : null}
    </div>
  );
}

export default Problem;
