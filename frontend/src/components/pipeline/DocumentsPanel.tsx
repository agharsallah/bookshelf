/**
 * Documents and their stage tracks. A long shelf shows only what is worth watching by
 * default: documents with work queued, running or failed that can run ("Active"). Books
 * whose work waits, held or outside a focus, move to "Waiting", out of the way until
 * released; "All" lists every one, a page at a time. Filters narrow it to the documents of
 * the matching jobs. With `onSteer`, each book can be put first, focused or held.
 */
import { useState } from 'react';
import type { JobPublic, QueueControlsUpdate } from '../../lib/api/types/jobs';
import type { DocumentLabel } from '../review/api';
import { BookControls } from './BookControls';
import { activeDocumentIds } from './filters';
import { stageProgress } from './model';
import { bookUpdate, bookWaits, type BookLists } from './steering';
import { ShowMore, useShowMore } from './ShowMore';
import { StageTrack } from './StageTrack';
import styles from './Pipeline.module.css';

const PAGE = 8;

export interface DocumentsPanelProps {
  documents: readonly DocumentLabel[];
  /** Every job loaded: the stage tracks and "Active" read from all of them. */
  jobs: readonly JobPublic[];
  /** The jobs the filters match, or null when nothing is filtered. */
  matching: readonly JobPublic[] | null;
  /** The queue's first, held and focused books (`bookLists`). */
  books?: BookLists;
  /** Change a book's steering; leave out to offer no controls. */
  onSteer?: (update: QueueControlsUpdate) => void;
  /** An update is in flight. */
  steering?: boolean;
}

type Scope = 'active' | 'waiting' | 'all';

const EMPTY: BookLists = { first: [], held: [], focus: [] };
const NOTHING: Record<Scope, string> = {
  active: 'No document has work queued, running or failed that can run now.',
  waiting: 'No book is waiting.',
  all: 'No document matches the filters.',
};

export function DocumentsPanel({ documents, jobs, matching, books = EMPTY, onSteer, steering = false }: DocumentsPanelProps) {
  const live = activeDocumentIds(jobs);
  const waiting = new Set([...live].filter((id) => bookWaits(books, id)));
  const active = new Set([...live].filter((id) => !waiting.has(id)));
  const [chosen, setScope] = useState<Scope | null>(null);
  const fallback: Scope = active.size > 0 ? 'active' : waiting.size > 0 ? 'waiting' : 'all';
  const scope: Scope = chosen === 'waiting' && waiting.size === 0 ? fallback : (chosen ?? fallback);
  const page = useShowMore(PAGE);
  const matched = matching ? new Set(matching.map((j) => j.document_id)) : null;
  const inScope = (id: string) => scope === 'all' || (scope === 'active' ? active : waiting).has(id);
  const inView = documents.filter((d) => (!matched || matched.has(d.id)) && inScope(d.id));
  const shown = inView.slice(0, page.limit);

  return (
    <section aria-labelledby="docs-title" className={styles.docs}>
      <div className={styles.sectionHead}>
        <h2 id="docs-title" className={styles.sectionTitle}>
          Documents <span className={styles.count}>{inView.length}</span>
        </h2>
        <div className={styles.segmented} role="group" aria-label="Which documents">
          <button type="button" aria-pressed={scope === 'active'} onClick={() => setScope('active')}>
            Active {active.size}
          </button>
          {waiting.size > 0 ? (
            <button type="button" aria-pressed={scope === 'waiting'} onClick={() => setScope('waiting')}>
              Waiting {waiting.size}
            </button>
          ) : null}
          <button type="button" aria-pressed={scope === 'all'} onClick={() => setScope('all')}>
            All {documents.length}
          </button>
        </div>
      </div>
      {documents.length === 0 ? <p className={styles.muted}>No documents yet. Ingest one from the library.</p> : null}
      {documents.length > 0 && inView.length === 0 ? (
        <p className={styles.muted}>{NOTHING[scope]}</p>
      ) : null}
      <ul className={styles.docList}>
        {shown.map((doc) => (
          <li key={doc.id} className={styles.doc}>
            <p className={styles.docHead}>
              <a href={`/documents/${doc.slug}`} className={`book-title ${styles.docTitle}`}>
                {doc.title}
              </a>
              <span className={styles.docStatus}>{doc.status?.replaceAll('_', ' ')}</span>
              {onSteer ? (
                <BookControls id={doc.id} title={doc.title} lists={books} disabled={steering} onAction={(action) => onSteer(bookUpdate(books, doc.id, action))} />
              ) : null}
            </p>
            <StageTrack label={doc.title} stages={stageProgress(doc.status ?? '', jobs.filter((j) => j.document_id === doc.id))} />
          </li>
        ))}
      </ul>
      <ShowMore shown={shown.length} total={inView.length} step={PAGE} noun="documents" onMore={page.more} onAll={page.all} />
    </section>
  );
}
