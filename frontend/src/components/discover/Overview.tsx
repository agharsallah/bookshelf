/**
 * What a paper says, part by part, with the sentences from the paper that back each part.
 * Without an overview, its abstract. All of it is text from outside: never rendered as HTML.
 */
import type { DiscoveryPaper, OverviewPart, PaperOverview } from '../../lib/api/types/discover';
import { plural } from '../../lib/discover/format';
import { Explained, useWords } from '../glossary/Explained';
import type { MarkedWord } from '../../lib/api/types/glossary';
import { pieces } from '../../lib/glossary/match';
import styles from './Discover.module.css';

const PARTS: readonly { key: OverviewPart | 'for_whom'; label: string }[] = [
  { key: 'problem', label: 'Problem' },
  { key: 'idea', label: 'Idea' },
  { key: 'key_result', label: 'Key result' },
  { key: 'limits', label: 'Limits' },
  { key: 'for_whom', label: 'Who should read it' },
];
const PART_LABEL = new Map<string, string>(PARTS.map((p) => [p.key, p.label]));

/** Problem, idea, result, limits and readers, each under its name. */
export function Parts({ overview }: { overview: PaperOverview }) {
  return (
    <dl className={styles.parts}>
      {PARTS.filter((p) => overview[p.key]).map((p) => (
        <div key={p.key} data-part={p.key}>
          <dt>{p.label}</dt>
          <dd>
            <Explained text={overview[p.key]} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function explanationOf(term: string, words: readonly MarkedWord[]): string | null {
  const [found] = pieces(term, words);
  return found?.word && found.text === term ? (found.word.meaning ?? null) : null;
}

/** The overview's own terms, in the glossary's easier words where it has them. */
export function Terms({ overview }: { overview: PaperOverview }) {
  const words = useWords();
  return (
    <dl className={styles.terms}>
      {overview.terms.map((t) => (
        <div key={t.term}>
          <dt>{t.term}</dt>
          <dd>{explanationOf(t.term, words) ?? t.meaning}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Quotes({ overview }: { overview: PaperOverview }) {
  return (
    <ul className={styles.quotes}>
      {overview.quotes.map((q, i) => (
        <li key={i}>
          <blockquote>{q.text}</blockquote>
          <span>Supports: {(PART_LABEL.get(q.supports) ?? q.supports).toLowerCase()}</span>
        </li>
      ))}
    </ul>
  );
}

export function Basis({ overview }: { overview: PaperOverview }) {
  return overview.basis === 'abstract' ? <p className={styles.basis}>Written from the abstract only: the full text could not be read.</p> : null;
}

function OverviewBody({ overview }: { overview: PaperOverview }) {
  return (
    <div className={styles.overview}>
      <Parts overview={overview} />
      {overview.terms.length > 0 ? (
        <details className={styles.more}>
          <summary>{plural(overview.terms.length, 'term')} explained</summary>
          <Terms overview={overview} />
        </details>
      ) : null}
      {overview.quotes.length > 0 ? (
        <details className={styles.more}>
          <summary>{plural(overview.quotes.length, 'quote')} from the paper</summary>
          <Quotes overview={overview} />
        </details>
      ) : null}
      <Basis overview={overview} />
    </div>
  );
}

/** The point first. `folded` keeps long lists short: the rest waits behind a line that opens it. */
export function Overview({ paper, folded = false }: { paper: Pick<DiscoveryPaper, 'overview' | 'abstract'>; folded?: boolean }) {
  const { overview, abstract } = paper;
  if (!overview && !abstract) return null;
  return (
    <>
      {overview?.takeaway ? <p className={styles.takeaway}><Explained text={overview.takeaway} /></p> : null}
      {overview && !folded ? (
        <OverviewBody overview={overview} />
      ) : (
        <details className={styles.more}>
          <summary>{overview ? 'Overview' : 'Abstract'}</summary>
          {overview ? <OverviewBody overview={overview} /> : <p className={styles.abstract}><Explained text={abstract ?? ''} /></p>}
        </details>
      )}
    </>
  );
}
