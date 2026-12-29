/** The news page in words: who told a story, and how much people reacted. */
import type { NewsLink } from '../api/types/discover';
import { plural } from './format';

const list = new Intl.ListFormat('en', { type: 'conjunction' });

export const joined = (names: readonly string[]): string => list.format(names);

/** "84 comments on Hacker News". */
export const reactions = (link: Pick<NewsLink, 'comments' | 'source'>): string | null =>
  link.comments ? `${plural(link.comments, 'comment')} on ${link.source}` : null;
