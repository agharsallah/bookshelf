import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../lib/api/errors';
import type { RunProgress } from '../../lib/api/types/discover';
import { activity, job, run } from '../../lib/discover/fixtures';
import { fakeApi } from '../review/testing/fakeApi';
import { emit, resetStream } from './testing';

vi.mock('../../lib/hooks/useJobStream', async () => (await import('./testing')).streamMock);
const { RunControl } = await import('./RunControl');

function show(live: RunProgress | null, start: () => unknown = () => run()) {
  const onFinished = vi.fn();
  const { api, calls } = fakeApi({ 'POST discovery/runs': start });
  render(<RunControl live={live} api={api} onFinished={onFinished} />);
  return { calls, onFinished };
}
const now = () => document.querySelector('[aria-current="step"]')?.textContent;

beforeEach(resetStream);

describe('<RunControl>', () => {
  it('finds more, follows each stage, and asks for the new page once at the end', async () => {
    const { calls, onFinished } = show(null);
    await userEvent.click(screen.getByRole('button', { name: 'Find more' }));
    expect(calls).toHaveLength(1);
    expect(now()).toMatch(/Looking for new papers/);
    expect(screen.queryByRole('button')).toBeNull();

    emit(job({ state: 'done' }));
    expect(now()).toMatch(/Choosing the best ones/);
    const write = job({ id: 'j3', kind: 'discovery_write' });
    emit(write);
    expect(now()).toMatch(/writing the digest/);
    expect(onFinished).not.toHaveBeenCalled();
    emit({ ...write, state: 'done' });
    emit({ ...write, state: 'done', duration_ms: 5 });
    expect(onFinished).toHaveBeenCalledTimes(1);
  });

  it('shows what went wrong and resumes on "Try again"', async () => {
    show(run({ state: 'failed', stage: 'rank', error: 'The model did not answer.' }), () => run({ state: 'queued', stage: 'rank', job_id: 'j2' }));
    expect(screen.getByText('The model did not answer.')).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(now()).toMatch(/Choosing the best ones/);
  });

  it('says plainly when nothing was good enough, and links to what was considered', () => {
    show(run({ state: 'done', stage: 'done', counts: { ...run().counts, found: 212, triaged: 40 } }));
    expect(screen.getByText('Nothing new was good enough on 23 December 2026')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'See what was considered' }).getAttribute('href')).toBe('/discover/runs/r1');
  });

  it('keeps the button when the run cannot start', async () => {
    show(null, () => {
      throw new ApiError({ status: 401, code: 'x', message: 'No key' });
    });
    await userEvent.click(screen.getByRole('button', { name: 'Find more' }));
    expect(await screen.findByText('Could not start it: No key')).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Find more' }) as HTMLButtonElement).disabled).toBe(false);
  });
});

describe('a run at work', () => {
  beforeEach(() => void vi.useFakeTimers({ now: Date.parse('2026-12-23T07:03:00Z') }));
  afterEach(() => void vi.useRealTimers());

  const follow = (live: RunProgress, answers: (() => RunProgress)[]) => {
    const onFinished = vi.fn();
    const { api, calls } = fakeApi({ 'GET discovery/runs/r1/progress': () => (answers.length > 1 ? answers.shift()! : answers[0]!)() });
    render(<RunControl live={live} api={api} onFinished={onFinished} />);
    return { calls, onFinished };
  };
  const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

  it('shows progress, searches and what was left out, then the next answer', async () => {
    const counts = { ...run().counts, found: 2944, eligible: 2310, rejected: { not_cited: 75 } };
    const ranking = run({ stage: 'rank', counts, activity: activity() });
    const later = activity({ step: { ...activity().step!, done: 1600 }, graded: [{ title: 'Memory for agents', grade: 4.3, note: 'Measured on two benchmarks.' }] });
    follow(ranking, [() => ranking, () => ({ ...ranking, activity: later })]);

    expect(screen.getByRole<HTMLProgressElement>('progressbar').value).toBe(1216);
    expect(screen.getByText('2,310 of 2,944 papers can be picked. Left out:')).toBeTruthy();
    expect(screen.getByText('Fewer than 10 citations').nextSibling?.textContent).toBe('75');
    expect(screen.getByText('Could not be read')).toBeTruthy();

    await wait(2100);
    expect(screen.getByRole<HTMLProgressElement>('progressbar').value).toBe(1600);
    expect(screen.getByText('Measured on two benchmarks.')).toBeTruthy();
  });

  it('keeps the last answer when one is lost, and stops asking once the run has ended', async () => {
    const writing = run({ stage: 'write', activity: activity({ step: null, reading: [{ title: 'Memory for agents', state: 'reading' }] }) });
    const lost = () => {
      throw new ApiError({ status: 502, code: 'x', message: 'Away' });
    };
    const done = () => run({ state: 'done', stage: 'done', counts: { ...run().counts, picked: 8 } });
    const { calls, onFinished } = follow(writing, [lost, done]);

    await wait(100);
    expect(screen.getByText('Memory for agents')).toBeTruthy();
    await wait(2100);
    expect(onFinished).toHaveBeenCalledTimes(1);
    const asked = calls.length;
    await wait(10_000);
    expect(calls).toHaveLength(asked);
  });
});
