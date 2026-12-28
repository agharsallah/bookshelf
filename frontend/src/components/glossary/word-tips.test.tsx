import { act, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { GlossaryWord } from '../../lib/api/types/glossary';
import { Explained, WordsProvider } from './Explained';
import { wordTips, type Explain } from './word-tips';

const RAG: GlossaryWord = { key: 'rag', term: 'Retrieval-augmented generation', names: ['Retrieval-augmented generation', 'RAG'], meaning: 'Looking <b>things</b> up first.', example: 'An open-book exam.' };
let page: AbortController;
const explain = vi.fn<Explain>();

const word = () => screen.getByRole('link', { name: 'RAG' });
const tip = () => screen.queryByRole('tooltip');
const pointer = (type: string, target: Element, pointerType = 'mouse') => act(() => void target.dispatchEvent(new PointerEvent(type, { bubbles: true, pointerType })));
const wait = (ms = 500) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.useFakeTimers();
  page = new AbortController();
  explain.mockReset().mockResolvedValue(RAG);
  wordTips(document, explain, page.signal);
  render(
    <WordsProvider words={[RAG]}>
      <p>
        <Explained text="RAG beats no RAG." />
      </p>
    </WordsProvider>,
  );
});

afterEach(() => {
  page.abort();
  document.querySelector('.word-tip')?.remove();
  vi.useRealTimers();
});

describe('a hard word', () => {
  it('is marked where it comes first and leads to its place in the glossary', () => {
    expect(screen.getAllByRole('link')).toHaveLength(1);
    expect(word().getAttribute('href')).toBe('/glossary#word-rag');
    expect(document.querySelector('p')?.textContent).toBe('RAG beats no RAG.');
  });

  it('explains itself while the pointer is on it or on the card', async () => {
    pointer('pointerover', word());
    await wait();
    expect(tip()?.textContent).toBe('Retrieval-augmented generationLooking <b>things</b> up first.An open-book exam.');
    expect(word().getAttribute('aria-describedby')).toBe(tip()?.id);
    pointer('pointerover', document.body);
    pointer('pointerover', tip()!);
    await wait();
    expect(tip()).toBeTruthy();
    pointer('pointerover', document.body);
    await wait();
    expect(tip()).toBeNull();
    expect(word().hasAttribute('aria-describedby')).toBe(false);
  });

  it('does not open for a pointer that only passes over it', async () => {
    pointer('pointerover', word());
    pointer('pointerover', document.body);
    await wait();
    expect(tip()).toBeNull();
  });

  it('explains itself to the keyboard, until Escape', async () => {
    act(() => word().focus());
    await wait();
    expect(tip()).toBeTruthy();
    act(() => void word().dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
    expect(tip()).toBeNull();
  });

  it('asks for its explanation once, and again when it did not come', async () => {
    const look = async () => {
      pointer('pointerover', word());
      await wait();
      pointer('pointerover', document.body);
      await wait();
    };
    explain.mockRejectedValueOnce(new Error('offline'));
    await look();
    expect(tip()).toBeNull();
    await look();
    await look();
    expect(explain.mock.calls).toEqual([['rag'], ['rag']]);
  });

  it('opens on the first tap and follows the link on the second', async () => {
    const tap = () => {
      pointer('pointerdown', word(), 'touch');
      const click = new MouseEvent('click', { bubbles: true, cancelable: true });
      act(() => {
        word().focus();
        word().dispatchEvent(click);
      });
      return click.defaultPrevented;
    };
    expect(tap()).toBe(true);
    await wait();
    expect(tip()).toBeTruthy();
    expect(tap()).toBe(false);
  });
});
