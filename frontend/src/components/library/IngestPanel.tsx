/**
 * Ingest island (inside the library's "Add a book" dialog): files waiting in
 * `library/` with one-click "Add to shelf", plus "Add an article by URL". Each
 * ingest's parse job is followed live over `/jobs/stream`; a duplicate (409) links to
 * the copy already on the shelf. An accepted ingest announces `INGESTED_EVENT`.
 * "Add as" sets the genre (book, paper, article) sent with each ingest; left at "detect",
 * a file starts as a book and a URL as an article until the paper detector says otherwise.
 * "Category" names the shelf section. "Add as it is" keeps every AI step waiting until you
 * start it from the book's page (`AiSteps`).
 */
import { useCallback, useEffect, useMemo, useState, type SubmitEvent } from 'react';
import { browserApi } from '../../lib/api/client';
import type { Page } from '../../lib/api/types';
import { GENRE_LABELS, GENRES, type Genre, type LibraryFile } from '../../lib/api/types/documents';
import type { JobState } from '../../lib/api/types/jobs';
import { useJobStream } from '../../lib/hooks/useJobStream';
import { problemOf, type ProblemInfo } from '../../lib/api/problem';
import { Problem } from '../common/Problem';
import { isFinished } from '../../lib/jobs/stream';
import { formatSize, ingest, INGESTED_EVENT, jobPhrase, type IngestOutcome } from './ingest';
import styles from './IngestPanel.module.css';

export interface IngestPanelProps {
  /** Files listed at render time; null when the server could not list them. */
  initialFiles: LibraryFile[] | null;
  initialProblem?: ProblemInfo | null;
  /** The genre chosen when the desk opens (`/library?add=paper`); null detects it. */
  initialGenre?: Genre | null;
  /** The shelf's categories, offered as you type one. */
  categories?: readonly string[];
}

type Pending = IngestOutcome | { kind: 'sending' };

export function IngestPanel({ initialFiles, initialProblem = null, initialGenre = null, categories = [] }: IngestPanelProps) {
  const [genre, setGenre] = useState<Genre | null>(initialGenre);
  const [files, setFiles] = useState<LibraryFile[] | null>(initialFiles);
  const [problem, setProblem] = useState<ProblemInfo | null>(initialProblem);
  const [outcomes, setOutcomes] = useState<Record<string, Pending>>({});
  const [url, setUrl] = useState('');
  const [category, setCategory] = useState('');
  const [asIs, setAsIs] = useState(false);

  const [watching, setWatching] = useState(false);
  const { jobs, track } = useJobStream({ enabled: watching });
  const unfinished = useMemo(
    () => Object.values(outcomes).some((o) => o.kind === 'accepted' && !isFinished(jobs[o.jobId]?.state)),
    [outcomes, jobs],
  );
  // Stay connected only while an ingest is still being parsed.
  useEffect(() => setWatching(unfinished), [unfinished]);

  const reload = useCallback(async () => {
    try {
      const page = await browserApi.get<Page<LibraryFile>>('library', { query: { limit: 100 } });
      setFiles(page.items);
      setProblem(null);
    } catch (error) {
      setProblem(problemOf(error));
    }
  }, []);

  useEffect(() => {
    if (initialFiles === null && initialProblem === null) void reload();
  }, [initialFiles, initialProblem, reload]);

  const add = async (key: string, body: { path: string } | { url: string }) => {
    setOutcomes((o) => ({ ...o, [key]: { kind: 'sending' } }));
    const chosen = category.trim();
    const outcome = await ingest(browserApi, {
      ...body,
      ...(genre ? { genre } : {}),
      ...(chosen ? { category: chosen } : {}),
      ...(asIs ? { as_is: true } : {}),
    });
    if (outcome.kind === 'accepted') {
      track(outcome.job);
      window.dispatchEvent(new CustomEvent(INGESTED_EVENT, { detail: { slug: outcome.slug } }));
    }
    setOutcomes((o) => ({ ...o, [key]: outcome }));
  };

  const submitUrl = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = url.trim();
    if (!value) return;
    void add(`url:${value}`, { url: value });
    setUrl('');
  };

  const urlKeys = Object.keys(outcomes).filter((k) => k.startsWith('url:'));
  const status = (key: string) => {
    const o = outcomes[key];
    return o ? <Status outcome={o} state={o.kind === 'accepted' ? jobs[o.jobId]?.state : undefined} /> : null;
  };

  return (
    <section className={styles.panel} aria-labelledby="ingest-title">
      <div className={styles.head}>
        <h2 id="ingest-title" className={styles.title}>
          {genre === 'paper' ? 'Add a paper' : genre === 'article' ? 'Add an article' : 'Add a book'}
        </h2>
        <p className={styles.sub}>
          {files === null
            ? 'Looking in library/…'
            : files.length === 0
              ? 'Every file in library/ is already on the shelf. Drop a PDF, EPUB, HTML or Markdown file there to add it.'
              : `${files.length} ${files.length === 1 ? 'file is' : 'files are'} waiting in library/.`}
        </p>
      </div>

      <label className={styles.genre}>
        <span>Add as</span>
        <select value={genre ?? ''} onChange={(e) => setGenre((GENRES as readonly string[]).includes(e.target.value) ? (e.target.value as Genre) : null)}>
          <option value="">Detect it (book or paper)</option>
          {GENRES.map((g) => (
            <option key={g} value={g}>
              {GENRE_LABELS[g]}
            </option>
          ))}
        </select>
      </label>

      <label className={styles.genre}>
        <span>Category</span>
        <input value={category} onChange={(e) => setCategory(e.target.value)} list="ingest-categories" maxLength={48} placeholder="None yet" />
        <datalist id="ingest-categories">
          {categories.map((c) => (
            <option key={c} value={c} />
          ))}
        </datalist>
      </label>

      <label className={styles.asIs}>
        <input type="checkbox" checked={asIs} onChange={(e) => setAsIs(e.target.checked)} aria-describedby="ingest-as-is-hint" />
        <span>Add as it is, without AI</span>
        <span id="ingest-as-is-hint" className={styles.hint}>
          You can read it at once, and search it once it is indexed. Start explanations, summaries and the rest later from its page.
        </span>
      </label>

      {problem ? <Problem inline title="The library folder could not be listed." problem={problem} /> : null}

      {files && files.length > 0 ? (
        <ul className={styles.files}>
          {files.map((file) => (
            <li key={file.path} className={styles.file}>
              <span className={styles.kind} data-kind={file.kind}>
                {file.path.split('.').pop()}
              </span>
              <span className={styles.name}>
                <span className={styles.suggested}>{file.suggested_title}</span>
                <span className={styles.path}>
                  {file.path}, {formatSize(file.size)}
                </span>
              </span>
              {outcomes[file.path] ? (
                status(file.path)
              ) : (
                <button type="button" className={styles.add} data-demo-off onClick={() => void add(file.path, { path: file.path })}>
                  Add to shelf
                </button>
              )}
            </li>
          ))}
        </ul>
      ) : null}

      <form className={styles.url} data-demo-off onSubmit={submitUrl}>
        <label htmlFor="ingest-url" className={styles.urlLabel}>
          Or add an article by URL
        </label>
        <div className={styles.urlRow}>
          <input
            id="ingest-url"
            type="url"
            required
            pattern="https?://.+"
            placeholder="https://example.com/essay"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
          <button type="submit" className={styles.add}>
            Add article
          </button>
        </div>
      </form>

      {urlKeys.length > 0 ? (
        <ul className={styles.files}>
          {urlKeys.map((key) => (
            <li key={key} className={styles.file}>
              <span className={styles.kind} data-kind="article">
                url
              </span>
              <span className={styles.name}>
                <span className={styles.path}>{key.slice(4)}</span>
              </span>
              {status(key)}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

function Status({ outcome, state }: { outcome: Pending; state: JobState | undefined }) {
  switch (outcome.kind) {
    case 'sending':
      return (
        <span className={styles.status} role="status">
          Adding…
        </span>
      );
    case 'duplicate':
      return (
        <span className={styles.status} role="status" data-tone="note">
          Already on the shelf.{' '}
          {outcome.slug ? <a href={`/documents/${outcome.slug}`}>Open it</a> : null}
        </span>
      );
    case 'failed':
      return <Problem inline title="Could not add it." problem={outcome.problem} />;
    case 'accepted': {
      const finished = isFinished(state);
      return (
        <span className={styles.status} role="status" data-tone={state === 'failed' ? 'bad' : finished ? 'good' : 'busy'}>
          {finished ? null : <span className={styles.spinner} aria-hidden="true" />}
          {jobPhrase(state)}.{' '}
          <a href={`/documents/${outcome.slug}`}>{state === 'done' ? 'Open' : 'Follow it'}</a>
        </span>
      );
    }
  }
}

export default IngestPanel;
