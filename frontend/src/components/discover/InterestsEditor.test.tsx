import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../lib/api/errors';
import type { Interests, InterestsPublic } from '../../lib/api/types/discover';
import { interests, job } from '../../lib/discover/fixtures';
import { fakeApi, type Call } from '../review/testing/fakeApi';
import { emit, resetStream } from './testing';

vi.mock('../../lib/hooks/useJobStream', async () => (await import('./testing')).streamMock);
const { InterestsEditor } = await import('./InterestsEditor');

const proposal = {
  interests: interests({ boost_keywords: ['tool use'] }),
  changes: [{ change: 'Prefer “tool use”', because: 'You saved four papers about it.' }],
  created_at: '2026-12-23T08:00:00Z',
};
const stored = (over: Partial<InterestsPublic> = {}): InterestsPublic => ({ interests: interests(), proposal: null, updated_at: null, ...over });
const patched = (call: Call) => stored({ interests: { ...interests(), ...(call.body as { interests: Partial<Interests> }).interests } });
const button = (name: string | RegExp) => screen.getByRole('button', { name }) as HTMLButtonElement;

function show(initial = stored(), routes: Parameters<typeof fakeApi>[0] = {}) {
  const { api, calls } = fakeApi(routes);
  render(<InterestsEditor initial={initial} api={api} />);
  return calls;
}

beforeEach(resetStream);

describe('the form', () => {
  it('saves only what changed', async () => {
    const calls = show(stored(), { 'PATCH discovery/interests': patched });
    expect(button('Save changes').disabled).toBe(true);
    await userEvent.type(screen.getByLabelText('Keywords to prefer', { selector: 'input' }), 'tool use{Enter}');
    await userEvent.click(button('Remove cs.AI'));
    await userEvent.type(screen.getByLabelText('arXiv categories', { selector: 'input' }), 'cs.CL{Enter}');
    await userEvent.click(button('Save changes'));

    expect(await screen.findByText(/^Saved\./)).toBeTruthy();
    expect(calls.map((c) => c.body)).toEqual([{ interests: { boost_keywords: ['tool use'], categories: ['cs.CL'] } }]);
    expect(button('Save changes').disabled).toBe(true);
  });

  it('marks a mistake beside its field and does not send it', async () => {
    show();
    const field = screen.getByLabelText('New papers');
    await userEvent.clear(field);
    await userEvent.type(field, '40');
    expect(field.getAttribute('aria-invalid')).toBe('true');
    expect(screen.getByText('Use a whole number from 0 to 15.')).toBeTruthy();
    expect(button('Save changes').disabled).toBe(true);
    await userEvent.click(button('Undo changes'));
    expect((field as HTMLInputElement).value).toBe('5');
  });

  it('keeps what you are working on, and refuses a name a topic has', async () => {
    const calls = show(stored(), { 'PATCH discovery/interests': patched });
    await userEvent.click(button('Add a goal'));
    const title = screen.getByLabelText('Goal');
    await userEvent.type(title, 'llm agents');
    expect(screen.getByText('A topic has this name.')).toBeTruthy();
    await userEvent.clear(title);
    await userEvent.type(title, 'Ship the review agent');
    await userEvent.type(screen.getByLabelText('What would help'), 'It misses bugs');
    await userEvent.click(button('Save changes'));
    expect(calls[0]?.body).toEqual({ interests: { goals: [{ title: 'Ship the review agent', detail: 'It misses bugs' }] } });
  });

  it('adds and removes topics', async () => {
    const calls = show(stored(), { 'PATCH discovery/interests': patched });
    await userEvent.click(button('Add a topic'));
    expect(screen.getByText('Give the topic a name.')).toBeTruthy();
    await userEvent.type(screen.getAllByLabelText('Name')[1]!, 'RAG');
    await userEvent.click(button('Remove topic LLM agents'));
    await userEvent.click(button('Save changes'));
    expect(calls.at(-1)?.body).toEqual({ interests: { topics: [{ name: 'RAG', description: '' }] } });
  });

  it('keeps what you typed when the API refuses it, with the reason by its field', async () => {
    show(stored(), {
      'PATCH discovery/interests': () => {
        throw new ApiError({ status: 422, code: 'x', message: 'interests.run_at: too early' });
      },
    });
    await userEvent.click(screen.getByLabelText(/Include one paper outside your topics/));
    await userEvent.click(button('Save changes'));
    expect(await screen.findByText('too early')).toBeTruthy();
    expect((screen.getByLabelText(/Include one paper outside your topics/) as HTMLInputElement).checked).toBe(false);
  });
});

describe('suggested changes', () => {
  const panel = () => within(screen.getByRole('region', { name: 'Suggested changes' }));

  it('asks for them and shows each with its reason once the job is done', async () => {
    const tune = job({ id: 't1', kind: 'tune_interests', payload: {} });
    show(stored(), { 'POST discovery/interests/tune': () => tune, 'GET discovery/interests': () => stored({ proposal }) });
    await userEvent.click(button('Suggest changes from my feedback'));
    expect(panel().getByText(/Looking at your feedback/)).toBeTruthy();
    emit({ ...tune, state: 'done' });
    expect(await screen.findByText('Prefer “tool use”')).toBeTruthy();
    expect(screen.getByText('You saved four papers about it.')).toBeTruthy();
  });

  it('says when nothing needs changing, and only offers to close it', async () => {
    show(stored({ proposal: { ...proposal, changes: [] } }), { 'DELETE discovery/interests/proposal': () => undefined });
    expect(panel().getByText(/nothing needs changing/)).toBeTruthy();
    expect(panel().getAllByRole('button').map((b) => b.textContent)).toEqual(['Close']);
    await userEvent.click(button('Close'));
    expect(await screen.findByRole('button', { name: 'Suggest changes from my feedback' })).toBeTruthy();
  });

  it('shows why it cannot suggest yet, and lets you ask again', async () => {
    const tune = job({ id: 't3', kind: 'tune_interests', payload: {} });
    show(stored(), { 'POST discovery/interests/tune': () => tune });
    await userEvent.click(button('Suggest changes from my feedback'));
    emit({ ...tune, state: 'failed', error: 'Tuning needs at least 3 reactions to papers and has 1.' });
    expect(screen.getByText('Tuning needs at least 3 reactions to papers and has 1.')).toBeTruthy();
    expect(button('Suggest changes from my feedback').disabled).toBe(false);
  });

  it('says so when your interests changed while it looked', async () => {
    const tune = job({ id: 't2', kind: 'tune_interests', payload: {} });
    show(stored(), { 'POST discovery/interests/tune': () => tune, 'GET discovery/interests': () => stored() });
    await userEvent.click(button('Suggest changes from my feedback'));
    emit({ ...tune, state: 'done', result: { skipped: 'your interests changed meanwhile' } });
    expect(await screen.findByText(/Ask again/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Accept' })).toBeNull();
  });

  it('puts accepted changes in the form', async () => {
    show(stored({ proposal }), { 'POST discovery/interests/proposal/accept': () => stored({ interests: proposal.interests }) });
    await userEvent.click(button('Accept'));
    expect(await screen.findByRole('button', { name: 'Remove tool use' })).toBeTruthy();
    expect(screen.queryByText('Prefer “tool use”')).toBeNull();
    expect(button('Save changes').disabled).toBe(true);
  });

  it('will not accept over changes you have not saved', async () => {
    show(stored({ proposal }));
    await userEvent.click(screen.getByLabelText(/Make a digest every day/));
    expect(button('Accept').disabled).toBe(true);
  });

  it('drops them, and keeps them on show when that fails', async () => {
    let down = true;
    show(stored({ proposal }), {
      'DELETE discovery/interests/proposal': () => {
        if (down) throw new ApiError({ status: 500, code: 'x', message: 'Down' });
        return undefined;
      },
    });
    await userEvent.click(button('Drop'));
    expect(await screen.findByText('Could not drop them: Down')).toBeTruthy();
    expect(screen.getByText('Prefer “tool use”')).toBeTruthy();
    down = false;
    await userEvent.click(button('Drop'));
    expect(await screen.findByText(/^Dropped\./)).toBeTruthy();
    expect(screen.queryByText('Prefer “tool use”')).toBeNull();
  });
});
