import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../lib/api/errors';
import type { DiscoveryPaper } from '../../lib/api/types/discover';
import { pickItems } from '../../lib/discover/card';
import { connections, job, overview, paper, pick } from '../../lib/discover/fixtures';
import { fakeApi } from '../review/testing/fakeApi';
import { deferred, emit, resetStream } from './testing';

vi.mock('../../lib/hooks/useJobStream', async () => (await import('./testing')).streamMock);
const { PaperList } = await import('./PaperList');

const refuse = (status: number, message: string, details: Record<string, unknown>[] = []) => new ApiError({ status, code: 'x', message, details });
const button = (name: string) => screen.getByRole('button', { name });

function show(over: Partial<DiscoveryPaper> = {}, routes: Parameters<typeof fakeApi>[0] = {}, props: { keepDismissed?: boolean } = {}) {
  const { api, calls } = fakeApi(routes);
  render(<PaperList items={pickItems([pick({ wildcard: true, paper: paper(over) })])} label="Papers" api={api} {...props} />);
  return calls;
}

beforeEach(resetStream);

describe('a paper card', () => {
  it('says what it is, why it was picked and what backs the overview', () => {
    show({
      overview: overview({ basis: 'abstract' }),
    });
    expect(screen.getByRole('link', { name: 'Agents that check their own work' }).getAttribute('rel')).toBe('noopener noreferrer');
    expect(screen.getByText('Outside your topics')).toBeTruthy();
    expect(screen.getByText('Matches your topic LLM agents')).toBeTruthy();
    expect(screen.getByText('Errors halve.')).toBeTruthy();
    expect(screen.getByText('Supports: key result')).toBeTruthy();
    expect(screen.getByText(/Written from the abstract only/)).toBeTruthy();
  });

  it('shows a part that lowers the score as negative', () => {
    const { api } = fakeApi();
    render(<PaperList items={pickItems([pick({ score: 0.25, score_parts: { interest: 0.3, affinity: -0.05 } })])} label="Papers" api={api} />);
    expect(screen.getByText('25 of 100')).toBeTruthy();
    expect(screen.getByText('−5')).toBeTruthy();
    expect(document.querySelectorAll('[data-lowers]')).toHaveLength(1);
  });

  it('shows hostile text as text and never links a script', () => {
    show({ title: '<img src=x onerror=alert(1)>', url: 'javascript:alert(1)', code_url: 'javascript:alert(2)' });
    expect(screen.getByRole('heading', { name: '<img src=x onerror=alert(1)>' })).toBeTruthy();
    expect(document.querySelector('img')).toBeNull();
    expect(screen.queryAllByRole('link')).toEqual([]);
  });
});

describe('feedback', () => {
  it('saves at once, holds the buttons while it is sent, and takes it back', async () => {
    const answer = deferred<DiscoveryPaper>();
    const calls = show({}, { 'POST discovery/papers/p1/feedback': () => answer.promise, 'DELETE discovery/papers/p1/feedback/save': () => paper() });

    await userEvent.click(button('Save'));
    expect(button('Saved').getAttribute('aria-pressed')).toBe('true');
    expect(button('Dismiss').getAttribute('aria-disabled')).toBe('true');
    await userEvent.click(button('Dismiss'));
    await act(async () => answer.resolve(paper({ feedback: ['save'] })));
    await userEvent.click(button('Saved'));

    expect(button('Save').getAttribute('aria-pressed')).toBe('false');
    expect(calls.map((c) => [c.method, c.body])).toEqual([['POST', { kind: 'save' }], ['DELETE', undefined]]);
  });

  it('puts back what was there when the API refuses, and says so', async () => {
    show({ feedback: ['save'] }, {
      'POST discovery/papers/p1/feedback': () => {
        throw refuse(500, 'Database down');
      },
    });
    await userEvent.click(button('Dismiss'));
    expect(await screen.findByText('Could not dismiss it: Database down')).toBeTruthy();
    expect(button('Saved')).toBeTruthy();
  });

  it('folds a dismissed paper into a line, with the focus on Undo', async () => {
    show({}, { 'POST discovery/papers/p1/feedback': () => paper({ feedback: ['dismiss'] }), 'DELETE discovery/papers/p1/feedback/dismiss': () => paper() });
    await userEvent.click(button('Dismiss'));
    expect(screen.queryByRole('article')).toBeNull();
    expect(document.activeElement).toBe(button('Undo'));
    await userEvent.click(button('Undo'));
    expect(await screen.findByRole('article')).toBeTruthy();
  });

  it('keeps a dismissed paper whole in the record of a past digest', () => {
    show({ feedback: ['dismiss'] }, {}, { keepDismissed: true });
    expect(screen.getByRole('article')).toBeTruthy();
    expect(button('Dismissed').getAttribute('aria-pressed')).toBe('true');
  });
});

describe('deep read', () => {
  const fetchJob = job({ id: 'f1', kind: 'paper_fetch', payload: {}, state: 'queued' });

  it('follows the download to a link to the paper on the shelf', async () => {
    const calls = show({}, { 'POST discovery/papers/p1/shelf': () => fetchJob });
    await userEvent.click(button('Deep read'));
    await userEvent.click(button('Adding…'));
    expect(calls).toHaveLength(1);
    emit({ ...fetchJob, state: 'done', result: { document_id: 'd1' } });
    expect(screen.getByRole('link', { name: 'Open the paper' }).getAttribute('href')).toBe('/documents/d1/paper');
  });

  it('offers to try again when the download fails, and does', async () => {
    let asked = 0;
    show({ shelf: { state: 'adding', document_slug: null, job_id: 'f1' } }, { 'POST discovery/papers/p1/shelf': () => ({ ...fetchJob, id: `f${(asked += 1) + 1}` }) });
    emit({ ...fetchJob, state: 'failed', error: 'The PDF is not public.' });
    expect(screen.getByText('The PDF is not public.')).toBeTruthy();
    await userEvent.click(button('Retry deep read'));
    expect(button('Adding…')).toBeTruthy();
    expect(screen.queryByText('The PDF is not public.')).toBeNull();
  });

  it('takes "already on the shelf" as an answer, and shows any other refusal', async () => {
    const refusals = [refuse(502, 'arXiv is down'), refuse(409, 'Already there', [{ slug: 'agents' }])];
    show({}, {
      'POST discovery/papers/p1/shelf': () => {
        throw refusals.shift();
      },
    });
    await userEvent.click(button('Deep read'));
    expect(await screen.findByText('arXiv is down')).toBeTruthy();
    await userEvent.click(button('Deep read'));
    expect((await screen.findByRole('link', { name: 'Open the paper' })).getAttribute('href')).toBe('/documents/agents/paper');
  });

  it('is not offered without an open PDF', () => {
    show({ arxiv_id: null });
    expect(screen.queryByRole('button', { name: 'Deep read' })).toBeNull();
    expect(screen.getByText('No open PDF, so no deep read')).toBeTruthy();
  });
});

describe('what a paper changes for you', () => {
  it('says where it meets what you read, and what to try on a goal', () => {
    show({ overview: overview(), connections: connections() });
    const part = screen.getByRole('region', { name: 'What it changes for you' });
    expect(part.textContent).toContain('Contradicts Reflexion');
    expect(screen.getByRole('link', { name: 'Reflexion' }).getAttribute('href')).toBe('/documents/reflexion/read/ch05/s02');
    expect(part.textContent).toContain('Try it on Ship the review agent');
  });

  it('compares an older paper when asked, and shows what was found', async () => {
    const calls = show(
      { overview: overview() },
      {
        'POST discovery/papers/p1/refresh': () => job({ id: 'j7', kind: 'refresh_pick', state: 'queued' }),
        'GET discovery/papers/p1': () => paper({ overview: overview(), connections: connections() }),
      },
    );
    await userEvent.click(button('Compare with what I know'));
    expect(calls[0]?.body).toEqual({ part: 'connections' });
    emit(job({ id: 'j7', kind: 'refresh_pick', state: 'done' }));
    expect(await screen.findByRole('region', { name: 'What it changes for you' })).toBeTruthy();
  });

  it('keeps the form open when a report could not be saved', async () => {
    show({ overview: overview() }, { 'PUT discovery/papers/p1/reports': () => Promise.reject(refuse(503, 'The database is away')) });
    await userEvent.click(button('Something wrong in the overview?'));
    await userEvent.click(button('Mark it'));
    expect((await screen.findByRole('alert')).textContent).toContain('The database is away');
    expect(button('Mark it')).toBeTruthy();
  });
});
