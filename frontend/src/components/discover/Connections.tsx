/**
 * What a paper changes for you: where it meets what you read, noted or were shown before, each
 * with a way back to it, and one thing to try on a goal of yours.
 */
import type { KnownItem, PaperRelationKind } from '../../lib/api/types/discover';
import { CONNECTIONS, paperHref } from '../../lib/discover/learn';
import { readerHref } from '../search/links';
import styles from './Connections.module.css';
import { ReportBox } from './ReportBox';
import type { PaperTexts } from './usePaper';

const RELATIONS: Record<PaperRelationKind, string> = {
  contradicts: 'Contradicts',
  supports: 'Backs up',
  extends: 'Goes further than',
  repeats: 'Says the same as',
};

const hrefOf = (known: KnownItem) => (known.paper_id ? paperHref(known.paper_id) : known.slug ? readerHref(known.slug, known.anchor) : null);

function Known({ known }: { known: KnownItem }) {
  const href = hrefOf(known);
  const name = known.kind === 'note' ? `your note on ${known.title}` : known.title;
  return href ? <a href={href}>{name}</a> : <span>{name}</span>;
}

export function Connections({ texts }: { texts: PaperTexts }) {
  const { paper, pending } = texts;
  const found = paper.connections;
  if (!paper.overview) return null;
  if (!found) {
    return (
      <button type="button" className={`btn ${styles.look}`} data-demo-off aria-disabled={pending !== null || undefined} onClick={() => texts.writeAgain('connections')}>
        Compare with what I know
      </button>
    );
  }
  if (found.relations.length === 0 && !found.try_this) return null;
  return (
    <section className={styles.connections} aria-label="What it changes for you">
      <h4>What it changes for you</h4>
      {found.relations.length > 0 ? (
        <ul>
          {found.relations.map((r, i) => (
            <li key={i} data-relation={r.relation}>
              <p className={styles.known}>
                <strong>{RELATIONS[r.relation]}</strong> <Known known={r.known} />
              </p>
              <p className={styles.text}>{r.text}</p>
              <details>
                <summary>What you read there</summary>
                <blockquote>{r.known.text}</blockquote>
              </details>
            </li>
          ))}
        </ul>
      ) : null}
      {found.try_this ? (
        <div className={styles.try}>
          <p className={styles.known}>
            <strong>Try it on</strong> {found.try_this.goal}
          </p>
          <p className={styles.text}>{found.try_this.text}</p>
        </div>
      ) : null}
      <ReportBox
        what="what it changes for you"
        report={texts.reportOf(CONNECTIONS)}
        onReport={(r) => texts.report({ source_key: CONNECTIONS, ...r })}
        onTakeBack={() => texts.takeBack(CONNECTIONS)}
        onAgain={() => texts.writeAgain('connections')}
        busy={pending !== null}
      />
    </section>
  );
}
