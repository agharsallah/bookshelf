/**
 * A run at work: its three stages, and under the current one what it is doing, how far it
 * is and how long that may take. What it searched, what it left out, the grades it gives and
 * the papers it reads show as they come. Only the step is announced to screen readers, not
 * every number.
 */
import type { ReactNode } from 'react';
import type { RunProgress } from '../../lib/api/types/discover';
import { quietText, readingWord, searchRows, startedText, stepView } from '../../lib/discover/activity';
import { plural } from '../../lib/discover/format';
import { rejections, stageSteps, type WorkStage } from '../../lib/discover/run';
import styles from './RunProgress.module.css';

interface Props {
  run: RunProgress;
  stage: WorkStage;
  /** Why it is not moving (a paused queue, no worker), else null. */
  note: string | null;
  now: number;
}

const STEP_WORDS = { done: 'Done', now: 'Now', next: 'Next' } as const;

export function RunProgressPanel({ run, stage, note, now }: Props) {
  // A stage that has just ended may still be the one the last report is about.
  const activity = run.stage === stage ? run.activity : null;
  const step = note ? null : stepView(activity, now);
  const quiet = note ? null : quietText(activity, now);
  return (
    <div className={styles.panel}>
      <div className={styles.head}>
        <p className={styles.title}>Your papers are on their way</p>
        <p className={styles.quiet}>{startedText(run.created_at, now)}</p>
      </div>
      <p className="visually-hidden" role="status">
        {note ?? step?.text ?? ''}
      </p>
      <ol className={styles.stages}>
        {stageSteps(stage).map((s) => (
          <li key={s.stage} data-state={s.state} aria-current={s.state === 'now' ? 'step' : undefined}>
            <span className={styles.state}>{STEP_WORDS[s.state]}</span>
            <div className={styles.body}>
              <p className={styles.label}>{s.label}</p>
              {s.state === 'now' ? (
                <>
                  {note ? <p className={styles.warn}>{note}</p> : null}
                  {step ? (
                    <div className={styles.step}>
                      <p className={styles.line}>
                        <span>{step.text}</span>
                        {step.count ? <span className={styles.numbers}>{step.count}</span> : null}
                      </p>
                      {step.total !== null ? <progress className={styles.bar} max={step.total} value={step.done ?? 0} aria-label={step.text} /> : null}
                      <p className={styles.quiet}>{[step.left, step.detail].filter(Boolean).join(' · ')}</p>
                    </div>
                  ) : null}
                </>
              ) : null}
              {s.stage === 'collect' && s.state !== 'next' ? <Searches run={run} open={s.state === 'now'} /> : null}
              {s.stage === 'rank' && s.state !== 'next' ? <Filtered run={run} open={s.state === 'now'} /> : null}
              {s.stage === 'write' && s.state === 'now' ? <Reading run={run} /> : null}
            </div>
          </li>
        ))}
      </ol>
      {quiet ? <p className={styles.warn}>{quiet}</p> : null}
      <p className={styles.quiet}>You can leave this page: it goes on without you.</p>
    </div>
  );
}

function Fold({ summary, open, children }: { summary: string; open: boolean; children: ReactNode }) {
  return (
    <details className={styles.fold} open={open}>
      <summary>{summary}</summary>
      {children}
    </details>
  );
}

function Searches({ run, open }: { run: RunProgress; open: boolean }) {
  const rows = searchRows(run.activity);
  if (rows.length === 0) return null;
  const { found } = run.counts;
  return (
    <Fold open={open} summary={open || !found ? 'What it searched' : `${plural(found, 'paper')} found. See what it searched`}>
      <ul className={styles.rows}>
        {rows.map((r) => (
          <li key={`${r.source} ${r.query}`}>
            <span className={styles.source}>{r.source}</span>
            <span>{r.query}</span>
            <span className={styles.numbers} data-failed={r.ok ? undefined : ''}>
              {r.result}
            </span>
          </li>
        ))}
      </ul>
    </Fold>
  );
}

function Filtered({ run, open }: { run: RunProgress; open: boolean }) {
  const { counts, activity } = run;
  const out = rejections(counts);
  if (counts.eligible === 0 && out.length === 0) return null;
  return (
    <>
      <p className={styles.small}>
        {`${counts.eligible.toLocaleString('en')} of ${plural(counts.found, 'paper')} can be picked.${out.length > 0 ? ' Left out:' : ''}`}
      </p>
      {out.length > 0 ? (
        <ul className={styles.rows} aria-label="Left out">
          {out.map((r) => (
            <li key={r.reason} data-plain>
              <span>{r.reason}</span>
              <span className={styles.numbers}>{r.count.toLocaleString('en')}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {open && activity && activity.graded.length > 0 ? (
        <div className={styles.block}>
          <p className={styles.small}>Just graded, out of 5</p>
          <ul className={styles.papers}>
            {activity.graded.map((g) => (
              <li key={g.title}>
                <span className={styles.grade}>{g.grade.toFixed(1)}</span>
                <span>
                  {g.title}
                  <span className={styles.why}>{g.note}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </>
  );
}

function Reading({ run }: { run: RunProgress }) {
  const papers = run.activity?.reading ?? [];
  if (papers.length === 0) return null;
  return (
    <ul className={styles.papers} aria-label="Chosen papers">
      {papers.map((p) => (
        <li key={p.title} data-state={p.state}>
          <span className={styles.state}>{readingWord(p.state)}</span>
          <span>{p.title}</span>
        </li>
      ))}
    </ul>
  );
}
