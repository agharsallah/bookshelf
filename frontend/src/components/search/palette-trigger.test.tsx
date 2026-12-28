import { act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { togglePalette } from './open-palette';
import { watchPalette } from './palette-trigger';

let fetched = 0;
const load = async () => {
  fetched += 1;
  return () => act(() => togglePalette());
};
const dialog = () => document.querySelector('[role="dialog"]');

// Once, like the layout's script: it listens for the rest of the visit.
beforeAll(() => {
  vi.stubGlobal('requestIdleCallback', vi.fn());
  watchPalette(load);
});

beforeEach(() => {
  document.body.innerHTML = '<button data-palette>Search or jump to…</button>';
  document.dispatchEvent(new Event('astro:page-load'));
});

describe('opening the palette', () => {
  it('waits for the page to go quiet before fetching it', () => {
    expect(fetched).toBe(0);
    expect(dialog()).toBeNull();
  });

  it('opens from the button and gives the focus back on Escape', async () => {
    const button = document.querySelector('button')!;
    await userEvent.click(button);
    await vi.waitFor(() => expect(dialog()).toBeTruthy());
    expect(document.activeElement?.getAttribute('role')).toBe('combobox');

    await act(() => userEvent.keyboard('{Escape}'));
    expect(dialog()).toBeNull();
    expect(document.activeElement).toBe(button);
  });

  it('opens and closes on the shortcut, fetched only once', async () => {
    await userEvent.keyboard('{Control>}k{/Control}');
    await vi.waitFor(() => expect(dialog()).toBeTruthy());
    await userEvent.keyboard('{Control>}k{/Control}');
    await vi.waitFor(() => expect(dialog()).toBeNull());
    expect(fetched).toBe(1);
  });
});
