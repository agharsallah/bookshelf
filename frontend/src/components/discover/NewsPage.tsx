/**
 * The first page of the news: the top stories, what people are talking about, and
 * one article to read. Sentences are ours; every entry links to where it was told.
 */
import type { ReactNode } from 'react';
import type { DigestNews, NewsStory } from '../../lib/api/types/discover';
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

/** So many stories fill the height beside the column; the others stand below, side by side. */
const BESIDE = 2;

function Stories({ stories, from = 1 }: { stories: NewsStory[]; from?: number }) {
  return (
    <ol className={from > 1 ? `${styles.stories} ${styles.more}` : styles.stories} start={from}>
      {stories.map((story) => (
        <li key={story.headline}>
          <h3>{story.headline}</h3>
          <p className={styles.text}>{story.text}</p>
          {story.why ? <p className={styles.why}>For you: {story.why}</p> : null}
          {story.sources.length > 1 ? <p className={styles.seen}>Seen on {joined(story.sources)}</p> : null}
          <p className={styles.links}>
            {story.links.map((link) => (
              <Where key={link.url} link={link} />
            ))}
          </p>
        </li>
      ))}
    </ol>
  );
}

export function NewsPage({ id, hidden, news, children }: NewsPageProps) {
  const { stories, talked_about: talked, worth_reading: read, missing } = news;
  return (
    <section id={id} className={styles.news} aria-label="News highlights" hidden={hidden}>
      <section className={styles.main} aria-label="Top stories">
        <div className={styles.lead}>
          <h2>Top stories</h2>
          <p className={styles.hint}>What several sources report, then the best of the rest</p>
          {stories.length > 0 ? (
            <Stories stories={stories.slice(0, BESIDE)} />
          ) : (
            <p className={styles.text}>No story stood out today.</p>
          )}
        </div>
        {stories.length > BESIDE ? <Stories stories={stories.slice(BESIDE)} from={BESIDE + 1} /> : null}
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
