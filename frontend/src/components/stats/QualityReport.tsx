/**
 * How good search, answers and the model's texts are (docs/QUALITY.md): the test questions run by
 * run, what you marked as wrong, and which version of which skill wrote it.
 */
import type { EvalRun, Quality, ReportedText } from '../../lib/api/types/quality';
import { longDay, plural } from '../../lib/discover/format';
import { paperHref } from '../../lib/discover/learn';
import { formatPercent, NONE } from './format';
import styles from './Stats.module.css';
import own from './QualityReport.module.css';

const MEASURES: readonly { key: string; label: string }[] = [
  { key: 'first', label: 'Right document first' },
  { key: 'found', label: 'Right document in the top 5' },
  { key: 'passage', label: 'Right passage found' },
  { key: 'facts', label: 'Expected facts in the answer' },
  { key: 'cited', label: 'Answer cites the right document' },
  { key: 'refused', label: 'Admits what the shelf does not say' },
];
const SHOWN = 4; // runs side by side
const PROBLEMS = { wrong: 'Wrong', unclear: 'Hard to understand', missing: 'Leaves something out' } as const;

function Runs({ runs }: { runs: readonly EvalRun[] }) {
  const shown = runs.slice(0, SHOWN);
  const latest = shown[0];
  if (!latest) {
    return (
      <p className={styles.empty}>
        The test questions have not been run yet. With the app running, use <code>uv run python -m app.evals</code> in <code>backend</code>, before and after a change to search or a skill.
      </p>
    );
  }
  return (
    <>
      <div className={own.scroll}>
        <table className={own.table}>
          <caption className="visually-hidden">The latest runs of the test questions, newest first</caption>
          <thead>
            <tr>
              <th scope="col">Test questions</th>
              {shown.map((run) => (
                <th key={run.at} scope="col">
                  {longDay(run.at)}
                  {run.note ? <span className={styles.sub}>{run.note}</span> : null}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {MEASURES.filter((m) => shown.some((run) => m.key in run.summary)).map((m) => (
              <tr key={m.key}>
                <th scope="row">{m.label}</th>
                {shown.map((run) => (
                  <td key={run.at}>{m.key in run.summary ? formatPercent(run.summary[m.key] ?? null) : NONE}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {latest.failed.length > 0 ? <p className={styles.lede}>Missed in the latest run: {latest.failed.join(', ')}.</p> : null}
    </>
  );
}

function Reports({ reports }: { reports: readonly ReportedText[] }) {
  return (
    <ul className={own.reports}>
      {reports.map((r) => (
        <li key={`${r.paper_id} ${r.source_key} ${r.created_at}`}>
          <strong>{PROBLEMS[r.problem]}</strong> <a href={paperHref(r.paper_id)}>{r.paper_title}</a>
          {r.note ? <p>{r.note}</p> : null}
          <span className={styles.sub}>
            {r.version}, {longDay(r.created_at)}, {r.resolved_at ? 'written again since' : 'still open'}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function QualityReport({ quality }: { quality: Quality }) {
  const marked = quality.writers.filter((w) => w.reported > 0);
  const written = quality.writers.reduce((sum, w) => sum + w.written, 0);
  return (
    <div className={own.quality}>
      <Runs runs={quality.runs} />
      <p className={styles.lede}>
        {plural(written, 'text')} written about papers. {marked.length > 0 ? `You marked some by ${marked.map((w) => `${w.version} (${w.reported})`).join(', ')}.` : 'You marked none as wrong: use “Something wrong?” under a text when it is.'}{' '}
        {quality.answers_saved > 0 ? `${plural(quality.answers_saved, 'answer')} saved, ${quality.answers_marked} marked.` : null}
      </p>
      {quality.reports.length > 0 ? <Reports reports={quality.reports} /> : null}
    </div>
  );
}
