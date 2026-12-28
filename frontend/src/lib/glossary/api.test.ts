import { describe, expect, it, vi } from 'vitest';
import { overview, paper } from '../discover/fixtures';
import { loadWords, paperWords, wordHref } from './api';

const word = (term: string) => ({ key: term.toLowerCase(), term, names: [term], meaning: `Easy ${term}.`, example: 'Like a shop.' });

describe('paperWords', () => {
  it('carries the words the papers use, with a meaning only for terms shown outright', () => {
    const papers = [paper({ abstract: 'We study agents.', overview: overview({ idea: 'Use tokens.', terms: [{ term: 'Self-check', meaning: 'Hard.' }] }) })];
    expect(paperWords(papers, [word('Agent'), word('Self-check'), word('Token'), word('Diffusion')])).toEqual([
      { key: 'self-check', names: ['Self-check'], meaning: 'Easy Self-check.' },
      { key: 'agent', names: ['Agent'] },
      { key: 'token', names: ['Token'] },
    ]);
  });
});

it('a page goes without words when they cannot be loaded', async () => {
  expect(await loadWords({ get: vi.fn().mockRejectedValue(new Error('down')) })).toEqual([]);
});

it('a word’s address survives the signs in it', () => {
  expect(wordHref('c++')).toBe('/glossary#word-c%2B%2B');
});
