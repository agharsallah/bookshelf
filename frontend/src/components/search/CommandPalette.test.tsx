import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { fakeApi } from '../review/testing/fakeApi';
import { CommandPalette } from './CommandPalette';

const doc = { id: 'm', slug: 'meadows', title: 'Thinking in Systems', authors: ['Donella Meadows'] };

function setup() {
  const visited: string[] = [];
  const onClose = vi.fn();
  const { api } = fakeApi({
    'GET search/suggest': () => ({
      items: [
        { kind: 'chapter', label: 'Stocks and flows', document: doc, anchor: 'ch01' },
        { kind: 'concept', label: 'stock', id: 'c1' },
      ],
    }),
  });
  render(<CommandPalette onClose={onClose} api={api} navigate={(href) => visited.push(href)} debounceMs={0} />);
  return { visited, onClose };
}

describe('CommandPalette', () => {
  it('is ready to type in, lists matches as you type, and opens the active one on Enter', async () => {
    const { visited, onClose } = setup();
    const box = screen.getByRole('combobox');
    expect(document.activeElement).toBe(box);
    await userEvent.type(box, 'stock');
    expect(await screen.findByRole('option', { name: /Stocks and flows/ })).toBeTruthy();
    await userEvent.keyboard('{ArrowDown}{Enter}');
    expect(visited).toEqual(['/concepts/c1']);
    expect(onClose).toHaveBeenCalledOnce();
  });

  it('opens a page of the site by name', async () => {
    const { visited } = setup();
    await userEvent.type(screen.getByRole('combobox'), 'badg');
    await screen.findByRole('option', { name: /Search for “badg”/ });
    await userEvent.keyboard('{Enter}');
    expect(visited).toEqual(['/you/badges']);
  });

  it('closes on Escape without going anywhere', async () => {
    const { visited, onClose } = setup();
    await userEvent.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalledOnce();
    expect(visited).toEqual([]);
  });
});
