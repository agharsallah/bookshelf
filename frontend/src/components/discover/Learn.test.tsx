import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { DiscoveryPaper } from '../../lib/api/types/discover';
import type { Explanation } from '../../lib/api/types/discoverLearning';
import { job, overview, paper } from '../../lib/discover/fixtures';
import { fakeApi } from '../review/testing/fakeApi';
import { emit, resetStream } from './testing';

vi.mock('../../lib/hooks/useJobStream', async () => (await import('./testing')).streamMock);
const { Learn } = await import('./Learn');
const { usePaper } = await import('./usePaper');

const button = (name: string | RegExp) => screen.getByRole('button', { name });

const made = (over: Partial<Explanation> = {}): Explanation => ({
  id: 'e1',
  kind: 'simple',
  question: null,
  title: 'A second pair of eyes',
  blocks: [{ type: 'paragraph', spans: [{ text: 'Think of a proofreader.', cites: [] }] }],
  check: null,
  basis: 'full_text',
  created_at: '2026-12-24T08:00:00Z',
  ...over,
});

function show(over: Partial<DiscoveryPaper> = {}, routes: Parameters<typeof fakeApi>[0] = {}) {
  const { api, calls } = fakeApi(routes);
  const shown = paper({ id: 'p1', ...over });
  const Shown = () => <Learn texts={usePaper(shown, api)} api={api} />;
  render(<Shown />);
  return calls;
}

beforeEach(resetStream);

describe('understanding a paper', () => {
  it('makes an explanation, then opens it', async () => {
    const calls = show(
      {},
      {
        'POST discovery/papers/p1/explanations': () => job({ id: 'j1', kind: 'explain_pick', state: 'queued' }),
        'GET discovery/papers/p1/explanations': () => [made()],
        'GET discovery/papers/p1': () => paper(),
      },
    );
    await userEvent.click(button('Explain it simply'));
    expect(calls[0]?.body).toEqual({ kind: 'simple' });
    expect(screen.getByRole('status').textContent).toContain('Writing an explanation');

    // One at a time: a second ask waits for the first.
    await userEvent.click(button('Draw how it works'));
    expect(calls).toHaveLength(1);

    emit(job({ id: 'j1', kind: 'explain_pick', state: 'done', result: { explanation_id: 'e1' } }));
    expect(await screen.findByText('Think of a proofreader.')).toBeTruthy();
    expect(button('Explained simply').getAttribute('aria-expanded')).toBe('true');
    expect(screen.queryByRole('button', { name: 'Explain it simply' })).toBeNull();
  });

  it('sends your question, and keeps it when it was refused', async () => {
    const calls = show({}, { 'POST discovery/papers/p1/explanations': () => Promise.reject(new Error('offline')) });
    const field = screen.getByRole<HTMLInputElement>('textbox');
    await userEvent.type(field, 'Is it slower?{Enter}');
    expect(calls[0]?.body).toEqual({ kind: 'question', question: 'Is it slower?' });
    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('Could not ask for it'));
    expect(field.value).toBe('Is it slower?');
  });

  it('says why an explanation could not be made, and lets you ask again', async () => {
    const calls = show({}, { 'POST discovery/papers/p1/explanations': () => job({ id: 'j1', kind: 'explain_pick', state: 'queued' }) });
    await userEvent.click(button('Draw how it works'));
    emit(job({ id: 'j1', kind: 'explain_pick', state: 'failed', error: 'The model is away' }));
    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('The model is away'));
    await userEvent.click(button('Draw how it works'));
    expect(calls).toHaveLength(2);
  });

  it('opens what was made before, and says when only the abstract was read', async () => {
    show(
      { explanations: [{ id: 'e1', kind: 'question', question: 'Is it slower?' }] },
      { 'GET discovery/papers/p1/explanations': () => [made({ kind: 'question', question: 'Is it slower?', basis: 'abstract' })] },
    );
    await userEvent.click(button('Is it slower?'));
    expect(await screen.findByText(/Made from the abstract only/)).toBeTruthy();
    expect(screen.getByText('Think of a proofreader.')).toBeTruthy();
    await userEvent.click(button('Is it slower?'));
    expect(screen.queryByText('Think of a proofreader.')).toBeNull();
  });
});

describe('an explanation that is wrong', () => {
  it('is written again with what you said about it', async () => {
    const ref = { id: 'e1', kind: 'question' as const, question: 'Is it slower?' };
    const report = { source_key: 'e1', problem: 'unclear' as const, note: 'Too many terms' };
    const calls = show(
      { explanations: [ref] },
      {
        'GET discovery/papers/p1/explanations': () => [made(ref)],
        'PUT discovery/papers/p1/reports': () => paper({ explanations: [ref], reports: [report] }),
        'POST discovery/papers/p1/explanations': () => job({ id: 'j1', kind: 'explain_pick', state: 'queued' }),
        'GET discovery/papers/p1': () => paper({ explanations: [ref] }),
      },
    );
    await userEvent.click(button('Is it slower?'));
    await userEvent.click(await screen.findByRole('button', { name: /Something wrong in this explanation/ }));
    await userEvent.click(screen.getByLabelText('I do not understand it'));
    await userEvent.type(screen.getByLabelText(/In your words/), 'Too many terms');
    await userEvent.click(button('Mark it'));
    expect(calls.at(-1)?.body).toEqual(report);

    await userEvent.click(await screen.findByRole('button', { name: 'Write it again' }));
    expect(calls.at(-1)?.body).toEqual({ kind: 'question', question: 'Is it slower?' });
    emit(job({ id: 'j1', kind: 'explain_pick', state: 'done', result: { explanation_id: 'e1' } }));
    await waitFor(() => expect(screen.queryByText(/You marked this/)).toBeNull());
  });
});

describe('keeping a paper', () => {
  it('asks its question again later, and stops when told to', async () => {
    const calls = show(
      { overview: overview() },
      {
        'POST discovery/papers/p1/cards': () => paper({ id: 'p1', remembered: ['overview'] }),
        'DELETE discovery/papers/p1/cards': () => paper({ id: 'p1', remembered: [] }),
      },
    );
    expect(screen.getByText('Why does checking help?')).toBeTruthy();
    await userEvent.click(button('Ask me again later'));
    await userEvent.click(await screen.findByRole('button', { name: /You will be asked again/ }));
    await screen.findByRole('button', { name: 'Ask me again later' });
    expect(calls.map((c) => c.method)).toEqual(['POST', 'DELETE']);
  });

  it('offers nothing to remember on an overview without a question', () => {
    show({ overview: overview({ check: null }) });
    expect(screen.queryByRole('button', { name: 'Ask me again later' })).toBeNull();
  });
});
