import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import type { SavedAnswer } from '../../lib/api/types/search';
import { fakeApi } from '../review/testing/fakeApi';
import { AnswerPanel } from './AnswerPanel';
import { SavedAnswerView } from './SavedAnswerView';

const blocks: SavedAnswer['blocks'] = [{ type: 'paragraph', spans: [{ text: 'Delays cause swings.', cites: [] }] }];
const saved = (over: Partial<SavedAnswer> = {}): SavedAnswer => ({ id: 'a1', question: 'Why delays?', blocks, sources: {}, model: 'm', problem: null, note: '', created_at: '2026-12-24T00:00:00Z', ...over });
const button = (name: string | RegExp) => screen.getByRole('button', { name });

describe('answers you keep', () => {
  it('saves a finished answer with its question and sources, then links to it', async () => {
    const { api, calls } = fakeApi({ 'POST search/answers': () => saved() });
    const none = () => undefined;
    render(<AnswerPanel state={{ phase: 'done', question: 'Why delays?', hits: null, answer: { blocks, sources: {}, dropped_cites: ['x:ch01'], model: 'm' } }} onCancel={none} onRetry={none} onClose={none} api={api} />);
    await userEvent.click(button('Save'));
    expect(calls[0]?.body).toEqual({ question: 'Why delays?', blocks, sources: {}, model: 'm' });
    expect((await screen.findByRole('link', { name: 'Saved' })).getAttribute('href')).toBe('/answers/a1');
  });

  it('marks one as wrong, takes it back, and forgets it', async () => {
    const { api, calls } = fakeApi({
      'PUT search/answers/a1/mark': (call) => saved({ note: '', ...(call.body as Partial<SavedAnswer>) }),
      'DELETE search/answers/a1': () => undefined,
    });
    render(<SavedAnswerView initial={saved()} api={api} />);
    await userEvent.click(button(/Something wrong in this answer/));
    await userEvent.type(screen.getByLabelText(/In your words/), 'It was 28%');
    await userEvent.click(button('Mark it'));
    expect(await screen.findByText(/You marked this as wrong: “It was 28%”\./)).toBeTruthy();
    await userEvent.click(button('It is fine after all'));
    expect(calls.map((c) => c.body)).toEqual([{ problem: 'wrong', note: 'It was 28%' }, { problem: null }]);
    await userEvent.click(button('Forget this answer'));
    expect(await screen.findByText(/Forgotten/)).toBeTruthy();
  });
});
