import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Glossary, GlossaryEntry } from '../../lib/api/types/glossary';
import { job } from '../../lib/discover/fixtures';
import { emit, resetStream } from '../discover/testing';
import { GlossaryList } from './GlossaryList';

vi.mock('../../lib/hooks/useJobStream', async () => (await import('../discover/testing')).streamMock);

const entry = (term: string, over: Partial<GlossaryEntry> = {}): GlossaryEntry => ({
  key: term.toLowerCase(),
  term,
  names: [term],
  meaning: `What ${term} is.`,
  example: 'Like a shop.',
  papers: [],
  paper_count: 0,
  ...over,
});
const RAG = entry('Retrieval', {
  names: ['Retrieval', 'RAG'],
  papers: [
    { title: 'On the shelf', slug: 'shelf', paper_id: null },
    { title: 'In a digest', slug: null, paper_id: 'p1' },
  ],
  paper_count: 5,
});
const glossary = (over: Partial<Glossary> = {}): Glossary => ({ entries: [entry('Token'), RAG, entry('Agent')], unread: 0, ...over });
const terms = () => [...document.querySelectorAll('dfn')].map((d) => d.textContent);
const noApi = { get: vi.fn(), post: vi.fn() };

beforeEach(resetStream);

describe('GlossaryList', () => {
  it('lists every word A–Z, each at the address its links lead to', () => {
    render(<GlossaryList initial={glossary()} api={noApi} />);
    expect(terms()).toEqual(['Agent', 'Retrieval', 'Token']);
    const shown = within(document.getElementById('word-retrieval')!);
    expect(shown.getByText('also RAG')).toBeTruthy();
    expect(shown.getByRole('link', { name: 'On the shelf' }).getAttribute('href')).toMatch(/^\/documents\/shelf\/paper/);
    expect(shown.getByRole('link', { name: 'In a digest' }).getAttribute('href')).toBe('/discover/papers/p1');
    expect(shown.getByText(/and 3 more papers/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Explain their words' })).toBeNull();
  });

  it('finds a word by any of its names', async () => {
    render(<GlossaryList initial={glossary()} api={noApi} />);
    await userEvent.type(screen.getByRole('searchbox', { name: 'Filter the words' }), 'rag');
    expect(terms()).toEqual(['Retrieval']);
  });

  it('has the waiting papers read and shows their words', async () => {
    const asked = job({ id: 'j9', kind: 'explain_words', state: 'queued' });
    const api = { get: vi.fn().mockResolvedValue(glossary({ entries: [entry('Weights')] })), post: vi.fn().mockResolvedValue(asked) };
    render(<GlossaryList initial={glossary({ unread: 2 })} api={api} />);
    expect(screen.getByText(/2 papers not looked at/)).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Explain their words' }));
    expect(api.post).toHaveBeenCalledWith('glossary/words');
    emit({ ...asked, state: 'done' });
    expect(await screen.findByText('Weights')).toBeTruthy();
    expect(screen.queryByText(/not looked at/)).toBeNull();
  });
});
