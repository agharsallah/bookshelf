/**
 * Understanding a paper and keeping it: a self-check from its overview, then what you ask for,
 * an explanation from zero, a drawing of how it works, or the answer to your own question.
 * What was made stays with the paper. Its text comes from outside and is rendered as blocks.
 */
import { useId, useState, type FormEvent } from 'react';
import type { DiscoveryPaper, ExplanationRef } from '../../lib/api/types/discover';
import type { DiscoverApi } from '../../lib/discover/api';
import { OVERVIEW, setRemembered } from '../../lib/discover/learn';
import { Blocks } from '../blocks/Blocks';
import { problemOf } from '../../lib/api/problem';
import { JobNote } from './JobNote';
import styles from './Learn.module.css';
import { ReportBox } from './ReportBox';
import { SelfCheckBox, type RememberSwitch } from './SelfCheckBox';
import type { PaperTexts } from './usePaper';
import { useExplanations } from './useExplanations';

const NAMES = { simple: 'Explained simply', visual: 'Drawn', question: 'Your question' } as const;
const MAKING = { simple: 'Writing an explanation', visual: 'Drawing it', question: 'Looking for the answer' } as const;
const MIN_QUESTION = 3;

const nameOf = (ref: ExplanationRef) => ref.question ?? NAMES[ref.kind];

function useRemembered(paper: Pick<DiscoveryPaper, 'id' | 'remembered'>, api: Pick<DiscoverApi, 'post' | 'delete'>) {
  const [keys, setKeys] = useState<readonly string[]>(paper.remembered);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = async (key: string, on: boolean) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      setKeys((await setRemembered(api, paper.id, key, on)).remembered);
    } catch (problem) {
      setError(`Could not change that: ${problemOf(problem).message}`);
    } finally {
      setBusy(false);
    }
  };
  const of = (key: string): RememberSwitch => ({ on: keys.includes(key), busy, set: (on) => void set(key, on) });
  return { of, error };
}

export function Learn({ texts, api }: { texts: PaperTexts; api: DiscoverApi }) {
  const { paper } = texts;
  const made = useExplanations(paper, api, () => void texts.reload());
  const remembered = useRemembered(paper, api);
  const [question, setQuestion] = useState('');
  const panel = useId();
  const { shown } = made;
  const has = (kind: ExplanationRef['kind']) => made.refs.some((r) => r.kind === kind);
  const readable = Boolean(paper.abstract || paper.arxiv_id || paper.pdf_url);
  const asked = question.trim();

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (asked.length >= MIN_QUESTION && (await made.ask('question', asked))) setQuestion('');
  };

  if (!readable) return null;
  return (
    <section className={styles.learn} aria-label="Understand and remember">
      {paper.overview?.check ? <SelfCheckBox check={paper.overview.check} remember={remembered.of(OVERVIEW)} /> : null}

      {made.refs.length > 0 ? (
        <ul className={styles.made} aria-label="Explanations of this paper">
          {made.refs.map((ref) => (
            <li key={ref.id}>
              <button type="button" aria-expanded={shown?.id === ref.id} aria-controls={panel} onClick={() => made.toggle(ref.id)}>
                {nameOf(ref)}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <div id={panel}>
        {shown ? (
          <div className={styles.explanation} role="region" aria-label={nameOf(shown)}>
            <h4>{shown.title}</h4>
            <Blocks blocks={shown.blocks} />
            {shown.basis === 'abstract' ? <p className={styles.note}>Made from the abstract only: the full text could not be read.</p> : null}
            {shown.check ? <SelfCheckBox key={shown.id} check={shown.check} remember={remembered.of(shown.id)} /> : null}
            <ReportBox
              key={`report-${shown.id}`}
              what="this explanation"
              report={texts.reportOf(shown.id)}
              onReport={(r) => texts.report({ source_key: shown.id, ...r })}
              onTakeBack={() => texts.takeBack(shown.id)}
              onAgain={() => void made.ask(shown.kind, shown.question ?? undefined)}
              busy={made.pending !== null}
            />
          </div>
        ) : null}
      </div>

      <div className={styles.row} data-demo-off>
        {(['simple', 'visual'] as const)
          .filter((kind) => !has(kind))
          .map((kind) => (
            <button key={kind} type="button" className={`btn ${styles.ask}`} data-demo-off aria-disabled={made.pending !== null || undefined} onClick={() => void made.ask(kind)}>
              {kind === 'simple' ? 'Explain it simply' : 'Draw how it works'}
            </button>
          ))}
        <form className={styles.form} onSubmit={(event) => void submit(event)}>
          <input
            type="text"
            aria-label={`Ask a question about ${paper.title}`}
            placeholder="Ask anything about this paper"
            value={question}
            maxLength={500}
            data-demo-off
            onChange={(event) => setQuestion(event.target.value)}
          />
          <button type="submit" className={`btn ${styles.ask}`} data-demo-off aria-disabled={made.pending !== null || asked.length < MIN_QUESTION || undefined}>
            Ask
          </button>
        </form>
      </div>
      <p className={styles.note} role="status">
        {made.pending && made.progress ? <JobNote making={MAKING[made.pending]} progress={made.progress} /> : null}
        {made.error ? <span className={styles.error}>{made.error}</span> : null}
        {remembered.error ? <span className={styles.error}>{remembered.error}</span> : null}
      </p>
    </section>
  );
}
