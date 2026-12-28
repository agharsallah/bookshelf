/**
 * One paper in any Discover list: what it is and why it is here, its overview, what
 * it changes for you, ways to understand and keep it, its numbers, and what you can do with it. Dismissing folds it into a line with "Undo",
 * except where the page is a record (`keepDismissed`): there the button just stays pressed.
 */
import { useState } from 'react';
import { browserApi } from '../../lib/api/client';
import type { DiscoverApi } from '../../lib/discover/api';
import { paperAnchor, type CardItem } from '../../lib/discover/card';
import { placeLine } from '../../lib/discover/format';
import { OVERVIEW } from '../../lib/discover/learn';
import { authorLine } from '../papers/labels';
import next from '../papers/next/Next.module.css';
import { Connections } from './Connections';
import styles from './Discover.module.css';
import { JobNote } from './JobNote';
import { Learn } from './Learn';
import { Overview } from './Overview';
import { PaperActions } from './PaperActions';
import { Facts, Marks, PaperLinks, PaperTitle } from './PaperFacts';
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

  const byline = [authorLine(paper.authors), placeLine(paper)].filter(Boolean).join(', ');
  return (
    <article id={paperAnchor(paper.id)} className={`${next.card} ${styles.card} ${styles.anchor}`} aria-labelledby={titleId} data-numbered={item.rank === null ? undefined : ''}>
      {item.rank === null ? null : (
        <span className={next.rank} aria-hidden="true">
          {item.rank}
        </span>
      )}
      <div className={next.body}>
        <Marks marks={item.marks} />
        <h3 id={titleId} className={`${next.title} ${styles.title}`}>
          <PaperTitle paper={paper} />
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
        <Facts paper={paper} />
        <PaperLinks item={item} paper={paper} />
        {item.score === null ? null : <ScoreParts parts={item.scoreParts} score={item.score} scale={scale} />}
      </div>

      <div className={next.actions}>
        <PaperActions paper={paper} feedback={feedback} shelf={shelf} keepDismissed={keepDismissed} focusDismiss={moved} onDismiss={dismiss} />
      </div>
    </article>
  );
}
