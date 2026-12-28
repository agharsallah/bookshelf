/**
 * The front page of a digest: its headline, the day's question, and its themes, each with the
 * numbers of its papers. A digest without a written front (the skill failed) lists its papers.
 */
import type { MouseEvent, ReactNode } from 'react';
import type { DigestBody, DigestQuestion } from '../../lib/api/types/discover';
import type { DiscoverApi } from '../../lib/discover/api';
import type { CardItem } from '../../lib/discover/card';
import type { ThemeGroup } from '../../lib/discover/reading';
import { DailyQuestion } from './DailyQuestion';
import styles from './DigestFront.module.css';

export interface DigestFrontProps {
  id: string;
  hidden: boolean;
  digest: DigestBody | null;
  groups: readonly ThemeGroup[];
  question: DigestQuestion | null;
  link: (to: number, item: CardItem) => { href: string; onClick: (event: MouseEvent) => void };
  api: DiscoverApi;
  children?: ReactNode;
}

export function DigestFront({ id, hidden, digest, groups, question, link, api, children }: DigestFrontProps) {
  return (
    <section id={id} className={styles.front} aria-label="Front page" hidden={hidden}>
      {digest ? (
        <header className={styles.lead}>
          <h2>{digest.headline}</h2>
          {digest.intro ? <p>{digest.intro}</p> : null}
        </header>
      ) : null}
      <ul className={styles.themes} aria-label="Themes">
        {groups.map((group, g) => (
          <li key={g}>
            <h3>{group.title ?? 'Papers'}</h3>
            <p className={styles.numbers}>
              {[...group.items, ...group.also].map((item) => (
                <a key={item.paper.id} data-tone={item.marks[0]?.tone} title={item.paper.title} aria-label={`${item.rank}: ${item.paper.title}`} {...link(item.rank ?? 0, item)} aria-current={undefined}>
                  {item.rank}
                </a>
              ))}
            </p>
            {group.text ? <p className={styles.text}>{group.text}</p> : null}
          </li>
        ))}
      </ul>
      {question || digest?.primer ? (
        <div className={styles.aside}>
          {question ? <DailyQuestion question={question} api={api} /> : null}
          {digest?.primer ? (
            <details className={styles.primer} open={!question}>
              <summary>Good to know first: {digest.primer.concept}</summary>
              <p>{digest.primer.text}</p>
            </details>
          ) : null}
        </div>
      ) : null}
      {children ? <div className={styles.notes}>{children}</div> : null}
    </section>
  );
}
