import { describe, expect, it } from 'vitest';
import cases from '../../../../contracts/glossary-names.cases.json';
import { pieces, wordsIn } from './match';

const word = (...names: string[]) => ({ names });

describe('pieces', () => {
  it.each(cases)('finds $names as the backend does', ({ names, text, found }) => {
    const out = pieces(text, names.map((n) => word(n)));
    expect(out.filter((p) => p.word).map((p) => p.text)).toEqual(found);
    expect(out.map((p) => p.text).join('')).toBe(text);
  });

  it('leads every spelling to its word', () => {
    const llm = word('Large language model', 'LLM');
    expect(pieces('LLMs are large-language models.', [llm]).filter((p) => p.word === llm)).toHaveLength(2);
  });

  it('leaves a text alone when there is nothing to explain', () => {
    expect(pieces('Plain words.', [])).toEqual([{ text: 'Plain words.', word: null }]);
  });
});

it('wordsIn keeps only the words the texts use, in the glossary’s order', () => {
  const [agent, rag, token] = [word('Agent'), word('RAG'), word('Token')];
  expect(wordsIn(['Tokens for', null, 'an agent'], [agent, rag, token])).toEqual([agent, token]);
});
