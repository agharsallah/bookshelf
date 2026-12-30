import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { DigestNews, DiscoveryPaper } from '../../lib/api/types/discover';
import { connections, job, news, overview, paper, pick, question } from '../../lib/discover/fixtures';
import { fakeApi } from '../review/testing/fakeApi';
import { emit, resetStream } from './testing';

vi.mock('../../lib/hooks/useJobStream', async () => (await import('./testing')).streamMock);
const { DigestReader } = await import('./DigestReader');

const first: DiscoveryPaper = paper({ id: 'a', title: 'First paper', overview: overview(), connections: connections() });
const second: DiscoveryPaper = paper({ id: 'b', title: 'Second paper' });
const digest = { headline: 'Agents check themselves', intro: 'Two papers.', primer: null, themes: [{ title: 'Checking', text: 'Both check.', paper_ids: ['a', 'b'] }], news: null };

function show(routes: Parameters<typeof fakeApi>[0] = {}, { told = null, ...props }: { keepDismissed?: boolean; freshNews?: boolean; told?: DigestNews | null } = {}) {
  const { api, calls } = fakeApi(routes);
  render(<DigestReader run={{ id: 'r1', digest: { ...digest, news: told }, picks: [pick({ paper: first }), pick({ position: 1, track: 'proven', paper: second })] }} question={question()} api={api} {...props} />);
  return calls;
}
const sheet = () => screen.getByRole('article');
const index = () => within(screen.getByRole('navigation', { name: 'In this digest' }));

beforeEach(() => {
  resetStream();
  localStorage.clear();
  history.replaceState(null, '', '/discover');
});

describe('leafing through a digest', () => {
  it('opens on the front page, with the question of the day and no paper', () => {
    show();
    expect(screen.getByRole('heading', { name: 'Agents check themselves' })).toBeTruthy();
    expect(screen.getByRole('textbox', { name: 'Your answer' })).toBeTruthy();
    expect(screen.queryByRole('article')).toBeNull();
  });

  it('shows one paper at a time, and the address follows', async () => {
    show();
    await userEvent.click(screen.getByRole('button', { name: /Next: First paper/ }));
    expect(sheet().getAttribute('aria-labelledby')).toBe('title-a');
    expect(location.hash).toBe('#paper-a');
    await userEvent.click(index().getByRole('link', { name: /Second paper/ }));
    expect(within(sheet()).getByRole('heading', { name: 'Second paper' })).toBeTruthy();
    expect(index().getByRole('link', { name: /First paper.*opened/ })).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Front page' }));
    expect(location.hash).toBe('');
    expect(screen.queryByRole('article')).toBeNull();
  });

  it('opens the paper a link names', () => {
    history.replaceState(null, '', '/discover#paper-b');
    show();
    expect(within(sheet()).getByRole('heading', { name: 'Second paper' })).toBeTruthy();
  });

  it('turns with the arrow keys, but not while you type or move between tabs', async () => {
    show();
    await userEvent.keyboard('{ArrowRight}');
    expect(location.hash).toBe('#paper-a');
    await userEvent.click(screen.getByRole('tab', { name: 'The point' }));
    await userEvent.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'For you' }).getAttribute('aria-selected')).toBe('true');
    expect(location.hash).toBe('#paper-a');
    await userEvent.click(screen.getByRole('tab', { name: 'Understand it' }));
    await userEvent.type(screen.getByRole('textbox', { name: /Ask a question/ }), 'why{ArrowLeft}');
    expect(location.hash).toBe('#paper-a');
  });

  it('strikes a dismissed paper out of the index until it is brought back', async () => {
    show({ 'POST discovery/papers/a/feedback': () => paper({ id: 'a', feedback: ['dismiss'] }), 'DELETE discovery/papers/a/feedback/dismiss': () => paper({ id: 'a' }) });
    await userEvent.keyboard('{ArrowRight}');
    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(index().getByRole('link', { name: /First paper.*dismissed/ })).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Undo' }));
    expect(index().queryByRole('link', { name: /dismissed/ })).toBeNull();
    expect(screen.getByRole('button', { name: 'Dismiss' })).toBeTruthy();
  });
});

describe('the news', () => {
  const parts = () => within(screen.getByRole('navigation', { name: 'Parts of this digest' }));

  it('is a part of its own, with its own index, apart from the papers', async () => {
    show({}, { told: news({ missing: ['TechCrunch'] }) });
    expect(screen.queryByRole('region', { name: 'News highlights' })).toBeNull();
    await userEvent.click(parts().getByRole('link', { name: /News/ }));
    expect(location.hash).toBe('#news');
    expect(screen.queryByRole('navigation', { name: 'In this digest' })).toBeNull();
    expect(screen.queryByRole('article')).toBeNull();
    const page = within(screen.getByRole('region', { name: 'News highlights' }));
    expect(page.getByText('Seen on Hacker News and Techmeme')).toBeTruthy();
    expect(page.getByText('For you: It touches your topic Agents.')).toBeTruthy();
    expect(page.getByRole('link', { name: 'Read on lava.example' }).getAttribute('href')).toBe('https://lava.example/a');
    expect(page.getByRole('link', { name: 'Publishing Git repos' })).toBeTruthy();
    expect(page.getByText(/TechCrunch could not be read/)).toBeTruthy();
    await userEvent.click(parts().getByRole('link', { name: /Papers/ }));
    expect(screen.getByRole('heading', { name: 'Agents check themselves' })).toBeTruthy();
  });

  it('is turned section by section, and ends where it began', async () => {
    history.replaceState(null, '', '/discover#news');
    show({}, { told: news() });
    await userEvent.keyboard('{ArrowRight}');
    expect(location.hash).toBe('#news-discussions');
    await userEvent.click(screen.getByRole('button', { name: /Next: Engineering/ }));
    const page = within(screen.getByRole('region', { name: 'Engineering' }));
    expect(page.getByRole('link', { name: 'Types and agents' })).toBeTruthy();
    expect(screen.getByText('2 of 2')).toBeTruthy();
    await userEvent.keyboard('{ArrowRight}');
    expect(location.hash).toBe('#news-engineering');
    await userEvent.click(screen.getByRole('button', { name: 'Highlights' }));
    expect(location.hash).toBe('#news');
  });

  it('says so when no story was repeated', () => {
    history.replaceState(null, '', '/discover#news');
    show({}, { told: news({ stories: [], talked_about: [] }) });
    expect(screen.getByText(/No story stood out/)).toBeTruthy();
    expect(screen.queryByRole('region', { name: 'Talked about' })).toBeNull();
  });

  it('leaves no trace on a digest without news', () => {
    show();
    expect(screen.queryByRole('navigation', { name: 'Parts of this digest' })).toBeNull();
    expect(screen.getByRole('button', { name: /Next: First paper/ })).toBeTruthy();
  });
});

describe('a sheet', () => {
  it('keeps every part of a paper within reach', async () => {
    history.replaceState(null, '', '/discover#paper-a');
    show();
    const open = (name: string) => userEvent.click(screen.getByRole('tab', { name }));
    const panel = () => within(screen.getByRole('tabpanel'));
    expect(screen.getByText('An agent that checks its work makes half the errors.')).toBeTruthy();
    expect(panel().getByText('Errors halve.')).toBeTruthy();
    await open('For you');
    expect(panel().getByText('Matches your topic LLM agents')).toBeTruthy();
    expect(panel().getByText('Contradicts')).toBeTruthy();
    await open('Understand it');
    expect(panel().getByText('Why does checking help?')).toBeTruthy();
    expect(panel().getByText('A second look by the same model.')).toBeTruthy();
    for (const name of ['Explain it simply', 'Draw how it works', 'Ask me again later', 'Ask']) expect(panel().getByRole('button', { name })).toBeTruthy();
    await open('Evidence');
    expect(panel().getByText('errors drop by 51%')).toBeTruthy();
    expect(panel().getByText('62 of 100')).toBeTruthy();
  });

  it('goes on making an explanation while you read another paper', async () => {
    history.replaceState(null, '', '/discover#paper-a');
    const made = { id: 'x1', kind: 'simple', question: null, title: 'Two looks', blocks: [], check: null, basis: 'full_text', created_at: '' };
    show({
      'POST discovery/papers/a/explanations': () => job({ id: 'j9', kind: 'explain_pick' }),
      'GET discovery/papers/a/explanations': () => [made],
      'GET discovery/papers/a': () => first,
    });
    await userEvent.click(screen.getByRole('tab', { name: 'Understand it' }));
    await userEvent.click(screen.getByRole('button', { name: 'Explain it simply' }));
    await userEvent.click(index().getByRole('link', { name: /Second paper/ }));
    await act(async () => emit(job({ id: 'j9', kind: 'explain_pick', state: 'done', result: { explanation_id: 'x1' } })));
    await userEvent.click(index().getByRole('link', { name: /First paper/ }));
    expect(await screen.findByRole('heading', { name: 'Two looks' })).toBeTruthy();
  });
});

describe('the news alone', () => {
  const written = { 'POST discovery/runs/r1/news': () => job({ id: 'n1', kind: 'refresh_news', state: 'queued' }), 'GET discovery/runs/r1': () => ({ digest: { ...digest, news: news() } }) };

  it('is written for a digest without it, and then opens beside the papers', async () => {
    show(written, { freshNews: true });
    await userEvent.click(screen.getByRole('button', { name: 'Get today’s news' }));
    emit(job({ id: 'n1', kind: 'refresh_news', state: 'done' }));
    await userEvent.click(await screen.findByRole('link', { name: /^News/ }));
    expect(screen.getByRole('region', { name: 'Top stories' })).toBeTruthy();
  });

  it('says why it could not be written, and can be asked again', async () => {
    show(written, { freshNews: true, told: news() });
    await userEvent.click(screen.getByRole('link', { name: /^News/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Get the latest news' }));
    emit(job({ id: 'n1', kind: 'refresh_news', state: 'failed', error: 'The sources gave nothing new to tell.' }));
    expect((await screen.findByRole('alert')).textContent).toContain('nothing new');
    expect(screen.getByRole('button', { name: 'Get the latest news' })).toBeTruthy();
  });

  it('is not offered for an older digest', () => {
    show();
    expect(screen.queryByRole('button', { name: 'Get today’s news' })).toBeNull();
  });
});
