/** Links out of the news: to the page itself, and to what readers said about it. */
import type { NewsLink } from '../../lib/api/types/discover';
import { reactions } from '../../lib/discover/news';
import styles from './NewsPage.module.css';

export function Out({ href, children }: { href: string; children: string }) {
  return (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  );
}

/** "Read on lava.security · 153 comments on Hacker News". `read` false: the title is the link. */
export function Where({ link, read = true }: { link: NewsLink; read?: boolean }) {
  const discussion = link.discussion_url !== link.url ? link.discussion_url : null;
  if (!read && !discussion) return null;
  return (
    <span className={styles.where}>
      {read ? <Out href={link.url}>{`Read on ${link.site}`}</Out> : null}
      {discussion ? <Out href={discussion}>{reactions(link) ?? 'Discussion'}</Out> : null}
    </span>
  );
}
