import { act, render, screen } from '@testing-library/react';
import { fireEvent } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { DigestQuestion } from '../../lib/api/types/discover';
import { given, job, question } from '../../lib/discover/fixtures';
import { fakeApi } from '../review/testing/fakeApi';
import { emit, resetStream } from './testing';

vi.mock('../../lib/hooks/useJobStream', async () => (await import('./testing')).streamMock);
const { DailyQuestion } = await import('./DailyQuestion');

const grading = given({ state: 'grading', verdict: null, feedback: null, gap: null, expected: null, due: null });
const button = (name: string) => screen.getByRole('button', { name });
const click = async (name: string) => act(async () => { fireEvent.click(button(name)); await Promise.resolve(); });

function show(over: Partial<DigestQuestion> = {}, routes: Parameters<typeof fakeApi>[0] = {}) {
  const { api, calls } = fakeApi(routes);
  render(<DailyQuestion question={question(over)} api={api} />);
  return calls;
}

beforeEach(() => {
  resetStream();
  vi.useFakeTimers();
});
afterEach(() => vi.useRealTimers());

describe('the question of the day', () => {
  it('compares your answer with the paper once it is checked, and explains what was missing', async () => {
    const calls = show(
      {},
      {
        'POST discovery/answers': () => grading,
        'GET discovery/answers/a1': () => given(),
        'POST discovery/papers/p1/explanations': () => job({ id: 'j1', kind: 'explain_pick', state: 'queued' }),
        'GET discovery/papers/p1/explanations': () => [
          { id: 'e1', kind: 'question', question: 'q', title: 'Why errors grow', blocks: [{ type: 'paragraph', spans: [{ text: 'One slip feeds the next.', cites: [] }] }], check: null, basis: 'full_text', created_at: '' },
        ],
      },
    );
    await click('Check my answer');
    expect(calls).toEqual([]);

    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'It finds mistakes.' } });
    await click('Check my answer');
    expect(calls[0]?.body).toEqual({ paper_id: 'p1', kind: 'recall', source_key: 'overview', answer: 'It finds mistakes.' });
    expect(screen.queryByText('It catches errors before they spread.')).toBeNull();

    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByText('You have part of it.')).toBeTruthy();
    expect(screen.getByText('It catches errors before they spread.')).toBeTruthy();
    expect(screen.getByText(/comes back on 26 December 2026/)).toBeTruthy();

    await click('Explain it to me');
    expect(calls.at(-1)?.body).toMatchObject({ kind: 'question', question: expect.stringContaining('Error propagation') as string });
    emit(job({ id: 'j1', kind: 'explain_pick', state: 'done', result: { explanation_id: 'e1' } }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByText('One slip feeds the next.')).toBeTruthy();
  });

  it('steps aside once it was answered on an earlier visit', () => {
    show({ answer: given() });
    expect(screen.getByText(/Today’s question, answered/).closest('details')?.open).toBe(false);
  });

  it('goes away when skipped', async () => {
    const calls = show({ kind: 'guess' }, { 'POST discovery/answers': () => given({ state: 'skipped', answer: null }) });
    await click('Not today');
    expect(calls[0]?.body).toEqual({ paper_id: 'p1', kind: 'guess', source_key: 'overview' });
    expect(screen.queryByText('Why does checking help?')).toBeNull();
  });

  it('keeps your answer when it could not be checked, and tries again', async () => {
    const calls = show({ answer: { ...grading, state: 'failed', error: 'The model is away' } }, { 'POST discovery/answers/a1/grade': () => grading });
    expect(screen.getByText(/could not be checked: The model is away/)).toBeTruthy();
    await click('Check it again');
    expect(calls).toHaveLength(1);
    expect(screen.getByRole('status').textContent).toContain('Comparing your answer');
  });
});
