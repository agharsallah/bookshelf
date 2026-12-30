/**
 * The glossary page's list (island): every hard word of your papers once, filed A–Z, with what
 * it means, an example and papers that use it. The filter narrows as you type; papers whose
 * words were not looked at yet can be read from here.
 */
import { useState } from 'react';
import { browserApi, type ApiClient } from '../../lib/api/client';
import type { Glossary, GlossaryEntry, GlossaryPaper } from '../../lib/api/types/glossary';
import { plural } from '../../lib/discover/format';
import { explainWords, getGlossary, wordId } from '../../lib/glossary/api';
import { problemOf } from '../../lib/api/problem';
import { JobNote } from '../discover/JobNote';
import { useJobRun } from '../discover/useJobRun';
import { paperHref } from '../papers/tabs';
import filed from '../study/Glossary.module.css';
import { LetterIndex, letterId } from '../study/LetterIndex';
import { byLetter, matches } from '../study/listing';
import shared from '../study/Study.module.css';
import styles from './GlossaryList.module.css';

export interface GlossaryListProps {
  initial: Glossary;
  api?: Pick<ApiClient, 'get' | 'post'>;
}

const hrefOf = (paper: GlossaryPaper) => (paper.slug ? paperHref(paper.slug) : `/discover/papers/${paper.paper_id}`);

function Entry({ entry }: { entry: GlossaryEntry }) {
  const also = entry.names.filter((name) => name !== entry.term);
  const more = entry.paper_count - entry.papers.length;
  return (
    <div id={wordId(entry.key)} className={styles.entry}>
      <dt>
        <dfn>{entry.term}</dfn>
        {also.length > 0 ? <span className={styles.also}>also {also.join(', ')}</span> : null}
      </dt>
      <dd>
        <p>{entry.meaning}</p>
        <p className={styles.example}>{entry.example}</p>
        {entry.papers.length > 0 ? (
          <p className={styles.papers}>
            In{' '}
            {entry.papers.map((paper, i) => (
              <span key={hrefOf(paper)}>
                {i > 0 ? ', ' : ''}
                <a href={hrefOf(paper)}>{paper.title}</a>
              </span>
            ))}
            {more > 0 ? ` and ${plural(more, 'more paper')}` : ''}
          </p>
        ) : null}
      </dd>
    </div>
  );
}

export function GlossaryList({ initial, api = browserApi }: GlossaryListProps) {
  const [{ entries, unread }, setGlossary] = useState(initial);
  const [query, setQuery] = useState('');
  const reading = useJobRun<'words'>(async () => {
    try {
      setGlossary(await getGlossary(api));
    } catch (problem) {
      reading.setError(`The new words are ready, but could not be loaded: ${problemOf(problem).message}`);
    }
  });
  const shown = entries.filter((e) => matches(query, `${e.names.join(' ')} ${e.meaning}`));
  const sections = byLetter(shown, (e) => e.term);

  return (
    <section className={filed.glossary} aria-label="Glossary">
      {unread > 0 || reading.pending || reading.error ? (
        <div className={styles.unread} data-demo-off>
          <p role="status">
            {reading.pending && reading.progress ? <JobNote making="Explaining the hard words" progress={reading.progress} /> : `${plural(unread, 'paper')} not looked at for hard words yet.`}
            {reading.error ? <span className={styles.error}> {reading.error}</span> : null}
          </p>
          <button type="button" className="btn" data-demo-off aria-disabled={reading.pending !== null || undefined} onClick={() => void reading.start('words', () => explainWords(api))}>
            Explain their words
          </button>
        </div>
      ) : null}
      {entries.length === 0 ? null : (
        <>
          <div className={filed.head}>
            <div className={shared.toolbar}>
              <label className={shared.search}>
                <span className="visually-hidden">Filter the words</span>
                <input type="search" placeholder="Filter the words" value={query} onChange={(event) => setQuery(event.target.value)} />
              </label>
              <span className={shared.count} aria-live="polite">
                {query ? `${shown.length} of ${plural(entries.length, 'word')}` : plural(entries.length, 'word')}
              </span>
            </div>
            <LetterIndex present={new Set(sections.map((s) => s.letter))} />
          </div>
          {sections.length === 0 ? (
            <p className={shared.none}>
              No word matches “{query}”.{' '}
              <button type="button" className="btn btn-quiet" onClick={() => setQuery('')}>
                Clear the filter
              </button>
            </p>
          ) : (
            <div className={filed.sheet}>
              {sections.map((section) => (
                <section key={section.letter} className={filed.section} aria-labelledby={letterId(section.letter)}>
                  <h2 id={letterId(section.letter)} className={filed.letter} tabIndex={-1}>
                    {section.letter}
                  </h2>
                  <dl className={styles.entries}>
                    {section.items.map((entry) => (
                      <Entry key={entry.key} entry={entry} />
                    ))}
                  </dl>
                </section>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}

export default GlossaryList;
