import { describe, expect, it } from 'vitest';
import type { JobPublic, QueueStatus } from '../api/types/jobs';
import { job, run } from './fixtures';
import { rejections, runOutcome, runView, shortError, sourceNotes, stageSteps } from './run';

const jobs = (...list: JobPublic[]) => Object.fromEntries(list.map((j) => [j.id, j]));
const rank = (over: Partial<JobPublic> = {}) => job({ id: 'j2', kind: 'discovery_rank', created_at: '2026-12-23T07:01:00Z', ...over });

describe('runView', () => {
  it('starts from the run’s own stage before the stream has said anything', () => {
    expect(runView(null)).toEqual({ phase: 'idle' });
    expect(runView(run({ stage: 'rank' }))).toEqual({ phase: 'live', stage: 'rank', note: null });
  });

  it('follows the run from job to job, moving on as soon as a stage is done', () => {
    expect(runView(run(), jobs(job({ state: 'done' })))).toMatchObject({ phase: 'live', stage: 'rank' });
    expect(runView(run(), jobs(job({ state: 'done' }), rank()))).toMatchObject({ phase: 'live', stage: 'rank' });
    expect(runView(run(), jobs(job({ state: 'done' }), rank({ state: 'done' })))).toMatchObject({ stage: 'write' });
    expect(runView(run(), jobs(job({ id: 'j3', kind: 'discovery_write', state: 'done' })))).toEqual({ phase: 'finished' });
  });

  it('leaves the jobs of other runs, and other jobs, out of it', () => {
    const other = rank({ state: 'failed', payload: { run_id: 'r0' } });
    const fetch = job({ id: 'j9', kind: 'paper_fetch', state: 'failed' });
    expect(runView(run(), jobs(other, fetch))).toMatchObject({ phase: 'live', stage: 'collect' });
  });

  it('says why a queued stage waits', () => {
    const queue = { workers: [], unclaimed_kinds: ['discovery_collect'], paused: false } as unknown as QueueStatus;
    expect(runView(run(), jobs(job({ state: 'queued' })), queue)).toMatchObject({ note: 'Waiting: no worker is running' });
  });

  it('fails with the job’s error, or as cancelled', () => {
    expect(runView(run(), jobs(rank({ state: 'failed', error: 'No model\ntrace' })))).toEqual({ phase: 'failed', error: 'No model' });
    expect(runView(run(), jobs(job({ state: 'skipped' })))).toEqual({ phase: 'failed', error: 'It was cancelled.' });
    expect(runView(run({ state: 'failed', error: 'Down' }))).toEqual({ phase: 'failed', error: 'Down' });
  });

  it('is live again after a retry, though the stream still holds the failed attempt', () => {
    const failed = job({ id: 'old', state: 'failed', error: 'x' });
    expect(runView(run({ state: 'queued', job_id: 'new' }), jobs(failed))).toMatchObject({ phase: 'live', stage: 'collect' });
  });

  it('tells a run that chose nothing from one with papers to load', () => {
    const counts = run().counts;
    expect(runView(run({ state: 'done', stage: 'done' }))).toEqual({ phase: 'empty' });
    expect(runView(run({ state: 'done', stage: 'done', counts: { ...counts, picked: 4 } }))).toEqual({ phase: 'finished' });
  });
});

describe('a run in words', () => {
  it('marks the stages behind, now and ahead', () => {
    expect(stageSteps('rank').map((s) => s.state)).toEqual(['done', 'now', 'next']);
  });

  it('says what a missing source costs, and copes with one it does not know', () => {
    const [face, other] = sourceNotes({ huggingface: '503', newsource: 'timeout' });
    expect(face).toEqual({ source: 'huggingface', detail: '503', text: 'Hugging Face could not be read, so this digest misses its upvotes.' });
    expect(other?.text).toBe('newsource could not be read, so some papers may be missing.');
  });

  it('lists why papers were left out, the most common first, without empty reasons', () => {
    const counts = { ...run().counts, rejected: { on_shelf: 2, some_new_reason: 9, dismissed: 0 } };
    expect(rejections(counts)).toEqual([{ reason: 'Some new reason', count: 9 }, { reason: 'On your shelf, or on the way there', count: 2 }]);
  });

  it('shortens an error to its first line', () => {
    expect(shortError('\n  Boom \nat x')).toBe('Boom');
    expect(shortError('x'.repeat(400))).toHaveLength(200);
    expect(shortError(null)).toBe('It stopped without saying why.');
  });

  it('sums a past run up', () => {
    const picked = (n: number) => ({ state: 'done' as const, counts: { ...run().counts, picked: n } });
    expect([runOutcome(picked(0)), runOutcome(picked(1)), runOutcome(picked(8)), runOutcome(run({ state: 'failed' }))]).toEqual(['Nothing picked', '1 paper', '8 papers', 'Failed']);
  });
});
