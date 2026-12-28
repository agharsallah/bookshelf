/** Glossary API calls (docs/GLOSSARY.md), through an injected client. */
import type { ApiClient } from '../api/client';
import type { DiscoveryPaper } from '../api/types/discover';
import type { Glossary, GlossaryWord, MarkedWord } from '../api/types/glossary';
import type { JobPublic } from '../api/types/jobs';
import { wordsIn } from './match';

type Reader = Pick<ApiClient, 'get'>;

export const getGlossary = (api: Reader) => api.get<Glossary>('glossary');

/** Every word with its explanation. A page reads as well without them: a failure is no words. */
export const loadWords = (api: Reader) => api.get<GlossaryWord[]>('glossary/words').catch((): GlossaryWord[] => []);

/** Explain the hard words of the papers that were not read yet. */
export const explainWords = (api: Pick<ApiClient, 'post'>) => api.post<JobPublic>('glossary/words');

export const getWord = (api: Reader, key: string) => api.get<GlossaryWord>(`glossary/words/${encodeURIComponent(key)}`);

/** What a page has to carry for the hard words of these texts. */
export const marksFor = (texts: readonly (string | null | undefined)[], words: readonly GlossaryWord[]): MarkedWord[] =>
  wordsIn(texts, words).map(({ key, names }) => ({ key, names }));

/**
 * The words a Discover page marks: those its papers' abstracts and overviews use. The terms an
 * overview explains itself come with their meaning, which is easier than the overview's.
 */
export function paperWords(papers: readonly Pick<DiscoveryPaper, 'abstract' | 'overview'>[], words: readonly GlossaryWord[]): MarkedWord[] {
  const overviews = papers.flatMap((p) => p.overview ?? []);
  const texts = [...papers.map((p) => p.abstract), ...overviews.flatMap((o) => [o.takeaway, o.problem, o.idea, o.key_result, o.limits, o.for_whom])];
  const own = wordsIn(overviews.flatMap((o) => o.terms.map((t) => t.term)), words);
  return [...own.map(({ key, names, meaning }) => ({ key, names, meaning })), ...marksFor(texts, words.filter((w) => !own.includes(w)))];
}

/** Where a word stands on the glossary page. */
export const wordId = (key: string) => `word-${key}`;
export const wordHref = (key: string) => `/glossary#${encodeURIComponent(wordId(key))}`;
