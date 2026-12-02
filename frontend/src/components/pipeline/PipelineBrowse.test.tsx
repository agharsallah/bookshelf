import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it } from 'vitest';
import type { JobPublic } from '../../lib/api/types/jobs';
import { fakeApi } from '../review/testing/fakeApi';
import { PipelineView } from './PipelineView';

function job(overrides: Partial<JobPublic>): JobPublic {
  return {
    id: 'j1', kind: 'parse', document_id: 'd1', anchor: null, skill: null, skill_version: null, state: 'done', attempts: 1,
    error: null, result: null, run_mode: null, duration_ms: 10, created_at: '2026-09-23T10:00:00Z', started_at: null, finished_at: '2026-09-23T10:00:01Z',
    ...overrides,
  };
}

const attention = { id: 'd1', slug: 'attention', title: 'Attention Is All You Need', status: 'distilling' };
const ddia = { id: 'd2', slug: 'ddia', title: 'Designing Data-Intensive Applications', status: 'linked' };
const region = (name: RegExp) => screen.getByRole('region', { name });
const queuedJobs = (n: number) => Array.from({ length: n }, (_, i) => job({ id: `q${i}`, kind: 'summarize', state: 'queued', finished_at: null, queue_position: i + 1 }));

afterEach(() => window.history.replaceState(null, '', '/'));

describe('<PipelineView> on a long queue', () => {
  it('finds jobs by the words of a book title and keeps the search in the address bar', async () => {
    const jobs = [job({ id: 'a', state: 'queued', queue_position: 1 }), job({ id: 'b', document_id: 'd2', kind: 'embed', state: 'queued', queue_position: 2 })];
    render(<PipelineView jobs={jobs} documents={[attention, ddia]} api={fakeApi().api} live={false} />);

    await userEvent.type(screen.getByRole('searchbox'), 'data intensive');

    const queued = region(/^Queued/);
    expect(within(queued).getByText('Designing Data-Intensive Applications')).toBeTruthy();
    expect(within(queued).queryByText('Attention Is All You Need')).toBeNull();
    expect(screen.getByText(/1 of 2 jobs/)).toBeTruthy();
    expect(new URLSearchParams(window.location.search).get('q')).toBe('data intensive');

    await userEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
    expect(within(queued).getByText('Attention Is All You Need')).toBeTruthy();
    expect(window.location.search).toBe('');
  });

  it('lists queued jobs in the order they start, a page at a time', async () => {
    render(<PipelineView jobs={queuedJobs(45).reverse()} documents={[attention]} api={fakeApi().api} live={false} />);
    const queued = region(/^Queued/);
    const places = () => within(queued).getAllByText(/Queued, /).map((el) => el.textContent?.split(' · ')[0]);

    expect(places()).toHaveLength(20);
    expect(places()[0]).toBe('Queued, next in line');
    expect(within(queued).getByText('Showing 20 of 45 queued jobs.')).toBeTruthy();

    await userEvent.click(within(queued).getByRole('button', { name: 'Show 20 more' }));
    expect(places()).toHaveLength(40);
    await userEvent.click(within(queued).getByRole('button', { name: 'Show 5 more' }));
    expect(places()).toHaveLength(45);
    expect(within(queued).queryByRole('button', { name: /more/ })).toBeNull();
  });

  it('shows only documents with live or failed work until asked for all of them', async () => {
    render(<PipelineView jobs={[job({ id: 'a', state: 'failed' }), job({ id: 'b', document_id: 'd2' })]} documents={[attention, ddia]} api={fakeApi().api} live={false} />);
    const docs = region(/^Documents/);

    expect(within(docs).getByText('Attention Is All You Need')).toBeTruthy();
    expect(within(docs).queryByText('Designing Data-Intensive Applications')).toBeNull();

    await userEvent.click(within(docs).getByRole('button', { name: 'All 2' }));
    expect(within(docs).getByText('Designing Data-Intensive Applications')).toBeTruthy();
  });

  it('filters to a kind from its bar, and back', async () => {
    render(<PipelineView jobs={[job({ id: 'a' }), job({ id: 'b', kind: 'embed' })]} documents={[attention]} api={fakeApi().api} live={false} />);
    const kinds = region(/By kind/);

    await userEvent.click(within(kinds).getByRole('button', { name: 'Embed' }));
    expect(within(region(/Recently finished/)).queryByText('Parse')).toBeNull();
    expect((screen.getByRole('combobox', { name: 'Kind' }) as HTMLSelectElement).value).toBe('embed');

    await userEvent.click(within(kinds).getByRole('button', { name: 'Embed' }));
    expect(within(region(/Recently finished/)).getByText('Parse')).toBeTruthy();
  });

  it('puts a document first in the queue from its row', async () => {
    const queue = { workers: [], queued: 1, running: 0, unclaimed_kinds: [], paused: false, max_running: null, slots: 2, first_documents: [] };
    const { api, calls } = fakeApi({ 'PATCH jobs/queue': (call) => ({ ...queue, ...(call.body as object) }) });
    render(<PipelineView jobs={[job({ id: 'a', state: 'queued', queue_position: 1 })]} documents={[attention]} queue={queue} api={api} live={false} />);

    await userEvent.click(within(region(/^Documents/)).getByRole('button', { name: 'Put Attention Is All You Need first in the queue' }));

    expect(calls.map((c) => c.body)).toEqual([{ first_documents: ['d1'] }]);
    expect(await within(region(/^Documents/)).findByRole('button', { name: 'Stop putting Attention Is All You Need first in the queue' })).toBeTruthy();
  });

  it('focuses on one book: the others move to Waiting, and the focus lifts from its chip', async () => {
    const queue = { workers: [], queued: 2, running: 0, unclaimed_kinds: [], paused: false, max_running: null, slots: 2, focus_documents: [] as string[] };
    const { api, calls } = fakeApi({ 'PATCH jobs/queue': (call) => ({ ...queue, ...(call.body as object) }) });
    const jobs = [job({ id: 'a', state: 'queued', queue_position: 1 }), job({ id: 'b', document_id: 'd2', state: 'queued', queue_position: 2 })];
    render(<PipelineView jobs={jobs} documents={[attention, ddia]} queue={queue} api={api} live={false} />);
    const docs = region(/^Documents/);

    await userEvent.click(within(docs).getByRole('button', { name: 'Focus on Attention Is All You Need: only focused books run' }));

    expect(calls.map((c) => c.body)).toEqual([{ focus_documents: ['d1'] }]);
    expect(await within(docs).findByRole('button', { name: 'Active 1' })).toBeTruthy();
    expect(within(docs).queryByText('Designing Data-Intensive Applications')).toBeNull();
    await userEvent.click(within(docs).getByRole('button', { name: 'Waiting 1' }));
    expect(within(docs).getByText('Designing Data-Intensive Applications')).toBeTruthy();
    expect(within(docs).getByText('waits for the focus')).toBeTruthy();

    await userEvent.click(screen.getByRole('button', { name: 'Undo: Focus: Attention Is All You Need' }));
    expect(calls.at(-1)?.body).toEqual({ focus_documents: [] });
    expect(await within(docs).findByRole('button', { name: 'Active 2' })).toBeTruthy();
    expect(within(docs).queryByRole('button', { name: /^Waiting/ })).toBeNull();
  });

  it('holds one book from its row and releases it from the Waiting tab', async () => {
    const queue = { workers: [], queued: 2, running: 0, unclaimed_kinds: [], paused: false, max_running: null, slots: 2, held_documents: [] as string[] };
    const { api, calls } = fakeApi({ 'PATCH jobs/queue': (call) => ({ ...queue, ...(call.body as object) }) });
    const jobs = [job({ id: 'a', state: 'queued', queue_position: 1 }), job({ id: 'b', document_id: 'd2', state: 'queued', queue_position: 2 })];
    render(<PipelineView jobs={jobs} documents={[attention, ddia]} queue={queue} api={api} live={false} />);
    const docs = region(/^Documents/);

    await userEvent.click(within(docs).getByRole('button', { name: 'Hold Designing Data-Intensive Applications: its jobs wait' }));
    await userEvent.click(await within(docs).findByRole('button', { name: 'Waiting 1' }));
    await userEvent.click(within(docs).getByRole('button', { name: 'Release Designing Data-Intensive Applications: let its jobs run' }));

    expect(calls.map((c) => c.body)).toEqual([{ held_documents: ['d2'] }, { held_documents: [] }]);
    expect(await within(docs).findByRole('button', { name: 'Active 2' })).toBeTruthy();
  });

  it('opens with the filters the address asks for', () => {
    render(<PipelineView jobs={[job({ id: 'a' }), job({ id: 'b', state: 'failed' })]} documents={[attention]} initialFilters={{ state: 'failed' }} api={fakeApi().api} live={false} />);
    expect(screen.getByText('Nothing finished yet.')).toBeTruthy();
  });
});

describe('<PipelineView> with a kind turned off', () => {
  it('greys its queued jobs and links to that kind in Settings, unless a person sent one to run now', () => {
    const queue = { workers: [], queued: 2, running: 0, unclaimed_kinds: [], paused: false, max_running: null, slots: 2, kinds: { summarize: 'hold' as const } };
    const jobs = [
      job({ id: 'held', kind: 'summarize', state: 'queued', queue_position: 2 }),
      job({ id: 'urgent', kind: 'summarize', anchor: 'ch09', state: 'queued', queue_position: 1, run_now: true }),
    ];
    render(<PipelineView jobs={jobs} documents={[attention]} queue={queue} api={fakeApi().api} live={false} />);

    const links = within(region(/^Queued/)).getAllByRole('link', { name: 'Summarize is on hold: change it in Settings' });
    expect(links).toHaveLength(1);
    expect(links[0]?.getAttribute('href')).toBe('/settings#queue-kind-summarize');
    expect(links[0]?.closest('li')?.getAttribute('data-steered')).toBe('hold');
  });
});
