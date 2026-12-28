/**
 * Text whose hard words explain themselves: each is a link to the glossary that shows its
 * explanation when you point at it, reach it with the keyboard or tap it (`word-tips.ts`, which
 * the page must have: `WordTips.astro`). A word is marked once per text, where it comes first.
 */
import { createContext, use, type ReactNode } from 'react';
import type { MarkedWord } from '../../lib/api/types/glossary';
import { wordHref } from '../../lib/glossary/api';
import { pieces } from '../../lib/glossary/match';

const NONE: readonly MarkedWord[] = [];
const WordsContext = createContext(NONE);

/** The words the texts below may use. */
export function WordsProvider({ words, children }: { words: readonly MarkedWord[] | undefined; children: ReactNode }) {
  return <WordsContext value={words ?? NONE}>{children}</WordsContext>;
}

export const useWords = () => use(WordsContext);

export interface ExplainedProps {
  text: string;
  /** Instead of the provider's: in an Astro page there is none. */
  words?: readonly MarkedWord[];
}

export function Explained({ text, words }: ExplainedProps) {
  const known = useWords();
  const seen = new Set<string>();
  return (
    <>
      {pieces(text, words ?? known).map(({ text: part, word }, i) => {
        if (!word || seen.has(word.key)) return part;
        seen.add(word.key);
        // nofollow: Lighthouse reads `IR` as the Spanish "go", a link text that says nothing.
        return (
          <a key={i} className="hard-word" rel="nofollow" href={wordHref(word.key)} data-word={word.key}>
            {part}
          </a>
        );
      })}
    </>
  );
}

export default Explained;
