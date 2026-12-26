/**
 * One paper in any Discover list: what it is and why it is here, its overview, what
 * it changes for you, ways to understand and keep it, its numbers, and what you can do with it. Dismissing folds it into a line with "Undo",
 * except where the page is a record (`keepDismissed`): there the button just stays pressed.
 */
import { useState } from 'react';
import { browserApi } from '../../lib/api/client';
import type { DiscoverApi } from '../../lib/discover/api';
import { canDeepRead, paperAnchor, type CardItem } from '../../lib/discover/card';
import { externalUrl, placeLine, signalFacts } from '../../lib/discover/format';
import { OVERVIEW } from '../../lib/discover/learn';
import { authorLine } from '../papers/labels';
import next from '../papers/next/Next.module.css';
import { Connections } from './Connections';
import styles from './Discover.module.css';
import { JobNote } from './JobNote';
import { Learn } from './Learn';
import { Overview } from './Overview';
import { ReportBox } from './ReportBox';
import { ScoreParts } from './ScoreParts';
import { useFeedback } from './useFeedback';
import { usePaper } from './usePaper';
import { useShelf } from './useShelf';

export interface PaperCardProps {
  item: CardItem;
  /** The largest score part on the page, so every card's bars compare. */
  scale: number;
  folded?: boolean;
  keepDismissed?: boolean;
  api?: DiscoverApi;
}

function OutsideLink({ url, children }: { url: string | null; children: string }) {
  const href = externalUrl(url);
  return href ? (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  ) : null;
}

export function PaperCard({ item, scale, folded = false, keepDismissed = false, api = browserApi }: PaperCardProps) {
  const texts = usePaper(item.paper, api);
  const { paper } = texts;
  const feedback = useFeedback(paper, api);
  const shelf = useShelf(paper.id, paper.shelf, api);
  // Only after a click here: the button that had the focus is gone, so its opposite takes it.
  const [moved, setMoved] = useState(false);
  const titleId = `title-${paper.id}`;
  const dismissed = feedback.has('dismiss');
  const dismiss = (on: boolean) => {
    setMoved(true);
    void feedback.set('dismiss', on);
  };

  if (dismissed && !keepDismissed) {
    return (
      <div id={paperAnchor(paper.id)} className={`${next.dismissed} ${styles.anchor}`}>
        <span>
          Dismissed <em id={titleId}>{paper.title}</em>
        </span>
        <button type="button" className={`${next.linkButton} ${styles.action}`} data-demo-off autoFocus={moved} aria-describedby={titleId} aria-disabled={feedback.busy || undefined} onClick={() => dismiss(false)}>
          Undo
        </button>
      </div>
    );
  }

  const title = externalUrl(paper.url) ? <OutsideLink url={paper.url}>{paper.title}</OutsideLink> : paper.title;
  const byline = [authorLine(paper.authors), placeLine(paper)].filter(Boolean).join(', ');
  const facts = signalFacts(paper.signals);
  const toggle = (kind: 'save' | 'more_like_this', off: string, on: string) => (
    <button type="button" className={`btn ${styles.action} ${styles.toggle}`} data-demo-off aria-pressed={feedback.has(kind)} aria-disabled={feedback.busy || undefined} onClick={() => void feedback.set(kind, !feedback.has(kind))}>
      {feedback.has(kind) ? <span aria-hidden="true">✓</span> : null}
      {feedback.has(kind) ? on : off}
    </button>
  );

  return (
    <article id={paperAnchor(paper.id)} className={`${next.card} ${styles.card} ${styles.anchor}`} aria-labelledby={titleId} data-numbered={item.rank === null ? undefined : ''}>
      {item.rank === null ? null : (
        <span className={next.rank} aria-hidden="true">
          {item.rank}
        </span>
      )}
      <div className={next.body}>
        {item.marks.length > 0 ? (
          <ul className={styles.marks} aria-label="Kind of paper">
            {item.marks.map((m) => (
              <li key={m.label} data-tone={m.tone} title={m.hint}>
                {m.label}
              </li>
            ))}
          </ul>
        ) : null}
        <h3 id={titleId} className={`${next.title} ${styles.title}`}>
          {title}
        </h3>
        <p className={next.byline}>{byline}</p>
        {item.why.length > 0 ? (
          <ul className={styles.why} aria-label="Why it was picked">
            {item.why.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        ) : null}
        <Overview paper={paper} folded={folded} />
        {paper.overview ? (
          <ReportBox
            what="the overview"
            report={texts.reportOf(OVERVIEW)}
            onReport={(r) => texts.report({ source_key: OVERVIEW, ...r })}
            onTakeBack={() => texts.takeBack(OVERVIEW)}
            onAgain={() => texts.writeAgain('overview')}
            busy={texts.pending !== null}
          />
        ) : null}
        <Connections texts={texts} />
        <p className={styles.writing} role="status">
          {texts.progress ? <JobNote making={texts.pending === 'overview' ? 'Reading the paper again' : 'Comparing it with what you know'} progress={texts.progress} /> : null}
          {texts.error ? <span className={next.error}>{texts.error}</span> : null}
        </p>
        <Learn texts={texts} api={api} />
        {facts.length > 0 ? (
          <ul className={styles.facts} aria-label="In numbers">
            {facts.map((fact) => (
              <li key={fact}>{fact}</li>
            ))}
          </ul>
        ) : null}
        <p className={styles.links}>
          <OutsideLink url={paper.code_url}>Code</OutsideLink>
          <OutsideLink url={paper.project_url}>Project page</OutsideLink>
          <OutsideLink url={paper.pdf_url}>PDF</OutsideLink>
          {item.delivered ? <a href={item.delivered.href}>{item.delivered.label}</a> : null}
        </p>
        {item.score === null ? null : <ScoreParts parts={item.scoreParts} score={item.score} scale={scale} />}
      </div>

      <div className={next.actions}>
        {shelf.state === 'on_shelf' ? (
          shelf.href ? (
            <a className="btn btn-primary" href={shelf.href}>
              Open the paper
            </a>
          ) : (
            <span className={next.state}>On your shelf</span>
          )
        ) : canDeepRead(paper) ? (
          <button type="button" className={`btn btn-primary ${styles.action}`} data-demo-off aria-disabled={shelf.state === 'adding' || undefined} aria-busy={shelf.state === 'adding' || undefined} onClick={() => void shelf.start()}>
            {shelf.state === 'adding' ? 'Adding…' : shelf.state === 'failed' ? 'Retry deep read' : 'Deep read'}
          </button>
        ) : (
          <span className={next.status}>No open PDF, so no deep read</span>
        )}
        {toggle('save', 'Save', 'Saved')}
        {toggle('more_like_this', 'More like this', 'More like this')}
        <button
          type="button"
          className={`btn btn-quiet ${styles.action}`}
          data-demo-off
          autoFocus={moved}
          aria-pressed={keepDismissed ? dismissed : undefined}
          aria-disabled={feedback.busy || undefined}
          onClick={() => dismiss(!dismissed)}
        >
          {dismissed ? 'Dismissed' : 'Dismiss'}
        </button>
        <span className={next.status} aria-live="polite">
          {shelf.note}
          {shelf.error ? <span className={next.error}>{shelf.error}</span> : null}
          {feedback.error ? <span className={next.error}>{feedback.error}</span> : null}
        </span>
      </div>
    </article>
  );
}
