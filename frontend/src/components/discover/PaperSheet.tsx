/**
 * One paper on one sheet: the sentence to keep, set large, then what it says, what it changes
 * for you, ways to understand it and what backs it, one at a time behind tabs. The tabs stay
 * mounted, so an answer being made or a question half typed survives a look elsewhere.
 */
import { useEffect, useId, useState, type KeyboardEvent, type ReactNode } from 'react';
import { browserApi } from '../../lib/api/client';
import type { MarkedWord } from '../../lib/api/types/glossary';
import type { DiscoverApi } from '../../lib/discover/api';
import { paperAnchor, type CardItem } from '../../lib/discover/card';
import { placeLine } from '../../lib/discover/format';
import { OVERVIEW } from '../../lib/discover/learn';
import { scoreScale } from '../../lib/discover/score';
import { Explained, WordsProvider } from '../glossary/Explained';
import { authorLine } from '../papers/labels';
import { Connections } from './Connections';
import discover from './Discover.module.css';
import { JobNote } from './JobNote';
import { Learn } from './Learn';
import { Basis, Parts, Quotes, Terms } from './Overview';
import { PaperActions } from './PaperActions';
import { Facts, Marks, PaperLinks, PaperTitle } from './PaperFacts';
import styles from './PaperSheet.module.css';
import { ReportBox } from './ReportBox';
import { ScoreParts } from './ScoreParts';
import { useFeedback } from './useFeedback';
import { usePaper } from './usePaper';
import { useShelf } from './useShelf';

const TABS = [
  { key: 'point', label: 'The point' },
  { key: 'you', label: 'For you' },
  { key: 'learn', label: 'Understand it' },
  { key: 'proof', label: 'Evidence' },
] as const;
type TabKey = (typeof TABS)[number]['key'];

export interface PaperSheetProps {
  item: CardItem;
  /** The largest score part of the digest, so every sheet's bars compare. */
  scale?: number;
  /** Another sheet is on top. */
  hidden?: boolean;
  keepDismissed?: boolean;
  onDismissed?: (id: string, dismissed: boolean) => void;
  api?: DiscoverApi;
}

export function PaperSheet({ item, scale = scoreScale([item.scoreParts]), hidden = false, keepDismissed = false, onDismissed, api = browserApi }: PaperSheetProps) {
  const texts = usePaper(item.paper, api);
  const { paper } = texts;
  const { overview, connections } = paper;
  const feedback = useFeedback(paper, api);
  const shelf = useShelf(paper.id, paper.shelf, api);
  const [tab, setTab] = useState<TabKey>('point');
  // Only after a click here: the button that had the focus is gone, so its opposite takes it.
  const [moved, setMoved] = useState(false);
  const base = useId();
  const titleId = `title-${paper.id}`;
  const dismissed = feedback.has('dismiss');
  const dismiss = (on: boolean) => {
    setMoved(true);
    void feedback.set('dismiss', on);
  };
  useEffect(() => onDismissed?.(paper.id, dismissed), [onDismissed, paper.id, dismissed]);

  if (dismissed && !keepDismissed) {
    return (
      <article id={paperAnchor(paper.id)} className={`${styles.sheet} ${discover.anchor}`} aria-labelledby={titleId} hidden={hidden}>
        <h2 id={titleId} className={styles.gone}>
          {paper.title}
        </h2>
        <p className={styles.quiet}>You dismissed this paper. The next digests will bring fewer like it.</p>
        <p>
          <button type="button" className={`btn ${discover.action}`} data-demo-off autoFocus={moved} aria-describedby={titleId} aria-disabled={feedback.busy || undefined} onClick={() => dismiss(false)}>
            Undo
          </button>
        </p>
      </article>
    );
  }

  const onTabKey = (event: KeyboardEvent) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    const at = TABS.findIndex((t) => t.key === tab);
    const to = step ? TABS[(at + step + TABS.length) % TABS.length] : event.key === 'Home' ? TABS[0] : event.key === 'End' ? TABS.at(-1) : undefined;
    if (!to) return;
    event.preventDefault();
    setTab(to.key);
    document.getElementById(`${base}-tab-${to.key}`)?.focus();
  };
  const panel = (key: TabKey, children: ReactNode) => (
    <div id={`${base}-${key}`} role="tabpanel" aria-labelledby={`${base}-tab-${key}`} className={styles.panel} data-panel={key} hidden={tab !== key}>
      {children}
    </div>
  );
  const byline = [authorLine(paper.authors), placeLine(paper)].filter(Boolean).join(', ');
  const connected = Boolean(connections && (connections.relations.length > 0 || connections.try_this));

  return (
    <article id={paperAnchor(paper.id)} className={`${styles.sheet} ${discover.anchor}`} aria-labelledby={titleId} hidden={hidden}>
      <header className={styles.head}>
        <h2 id={titleId} className={styles.title} data-alone={overview?.takeaway ? undefined : ''}>
          <PaperTitle paper={paper} />
        </h2>
        <div className={styles.meta}>
          <Marks marks={item.marks} />
          <p>{byline}</p>
        </div>
        {overview?.takeaway ? (
          <p className={styles.takeaway}>
            <span className="marker">
              <Explained text={overview.takeaway} />
            </span>
          </p>
        ) : null}
      </header>

      <div className={styles.tabs} role="tablist" aria-label="About this paper">
        {TABS.map((t) => (
          <button
            key={t.key}
            id={`${base}-tab-${t.key}`}
            type="button"
            role="tab"
            aria-selected={tab === t.key}
            aria-controls={`${base}-${t.key}`}
            tabIndex={tab === t.key ? 0 : -1}
            onClick={() => setTab(t.key)}
            onKeyDown={onTabKey}
          >
            {t.label}
          </button>
        ))}
      </div>

      <p className={discover.writing} role="status">
        {texts.progress ? <JobNote making={texts.pending === 'overview' ? 'Reading the paper again' : 'Comparing it with what you know'} progress={texts.progress} /> : null}
        {texts.error ? <span className={styles.error}>{texts.error}</span> : null}
      </p>

      {panel(
        'point',
        overview ? (
          <>
            <Parts overview={overview} />
            <Basis overview={overview} />
            <ReportBox
              what="the overview"
              report={texts.reportOf(OVERVIEW)}
              onReport={(r) => texts.report({ source_key: OVERVIEW, ...r })}
              onTakeBack={() => texts.takeBack(OVERVIEW)}
              onAgain={() => texts.writeAgain('overview')}
              busy={texts.pending !== null}
            />
          </>
        ) : (
          <p className={discover.abstract}>{paper.abstract ? <Explained text={paper.abstract} /> : 'This paper has no summary and no abstract yet.'}</p>
        ),
      )}
      {panel(
        'you',
        <>
          {item.why.length > 0 ? (
            <section className={styles.picked}>
              <h3>Why it was picked</h3>
              <ul>
                {item.why.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            </section>
          ) : null}
          <Connections texts={texts} />
          {connections && !connected ? <p className={styles.quiet}>It does not touch anything you read, noted or work on so far.</p> : null}
        </>,
      )}
      {panel(
        'learn',
        <>
          <Learn texts={texts} api={api} />
          {overview && overview.terms.length > 0 ? (
            <section className={styles.words}>
              <h3>Words to know</h3>
              <Terms overview={overview} />
            </section>
          ) : null}
        </>,
      )}
      {panel(
        'proof',
        <>
          {overview && overview.quotes.length > 0 ? (
            <section>
              <h3>In the paper’s words</h3>
              <Quotes overview={overview} />
            </section>
          ) : null}
          <section className={styles.numbers}>
            <h3>In numbers</h3>
            <Facts paper={paper} />
            {item.score === null ? null : <ScoreParts parts={item.scoreParts} score={item.score} scale={scale} />}
            <PaperLinks item={item} paper={paper} />
            {overview && paper.abstract ? (
              <details className={discover.more}>
                <summary>Abstract</summary>
                <p className={discover.abstract}>
                  <Explained text={paper.abstract} />
                </p>
              </details>
            ) : null}
          </section>
        </>,
      )}

      <div className={styles.actions}>
        <PaperActions paper={paper} feedback={feedback} shelf={shelf} keepDismissed={keepDismissed} focusDismiss={moved} onDismiss={dismiss} />
      </div>
    </article>
  );
}

/** A sheet on a page of its own, with the glossary's words its texts use. */
export function WordedSheet({ words, ...sheet }: PaperSheetProps & { words: readonly MarkedWord[] }) {
  return (
    <WordsProvider words={words}>
      <PaperSheet {...sheet} />
    </WordsProvider>
  );
}
