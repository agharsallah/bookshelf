/**
 * The first page of the news: what several sources report, what people are talking about, and
 * one article to read. Sentences are ours; every entry links to where it was told.
 */
import type { ReactNode } from 'react';
import type { DigestNews } from '../../lib/api/types/discover';
import { joined } from '../../lib/discover/news';
import { Out, Where } from './NewsLinks';
import styles from './NewsPage.module.css';

export interface NewsPageProps {
  id: string;
  hidden: boolean;
  news: DigestNews;
  /** A way to write it again. */
  children?: ReactNode;
}

export function NewsPage({ id, hidden, news, children }: NewsPageProps) {
  const { stories, talked_about: talked, worth_reading: read, missing } = news;
  return (
    <section id={id} className={styles.news} aria-label="News highlights" hidden={hidden}>
      <section className={styles.main} aria-label="Top stories">
        <h2>Top stories</h2>
        <p className={styles.hint}>Seen in more than one place</p>
        {stories.length > 0 ? (
          <ol className={styles.stories}>
            {stories.map((story) => (
              <li key={story.headline}>
                <h3>{story.headline}</h3>
                <p className={styles.text}>{story.text}</p>
                <p className={styles.seen}>Seen on {joined(story.sources)}</p>
                <p className={styles.links}>
                  {story.links.map((link) => (
                    <Where key={link.url} link={link} />
                  ))}
                </p>
              </li>
            ))}
          </ol>
        ) : (
          <p className={styles.text}>No story was seen in more than one place today.</p>
        )}
      </section>
      <div className={styles.aside}>
        {talked.length > 0 ? (
          <section aria-label="Talked about">
            <h2>Talked about</h2>
            {talked.map((entry) => (
              <div key={entry.link.url} className={styles.entry}>
                <p className={styles.text}>{entry.text}</p>
                <Where link={entry.link} />
              </div>
            ))}
          </section>
        ) : null}
        {read ? (
          <section aria-label="Worth reading">
            <h2>Worth reading</h2>
            <div className={styles.entry}>
              <h3>
                <Out href={read.link.url}>{read.link.title}</Out>
              </h3>
              <p className={styles.text}>{read.text}</p>
              <p className={styles.hint}>{read.link.source}</p>
            </div>
          </section>
        ) : null}
      </div>
      <div className={styles.foot}>
        <p>
          Written from headlines and summaries, not the full articles.
          {missing.length > 0 ? ` ${joined(missing)} could not be read.` : ''}
        </p>
        {children}
      </div>
    </section>
  );
}
