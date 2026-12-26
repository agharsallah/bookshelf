import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { closableMenus } from './menus';

let page: AbortController;
const menu = () => document.querySelector('details')!;

beforeEach(() => {
  document.body.innerHTML = `
    <nav><details open><summary>Library</summary><a href="#papers">Papers</a><a href="#sets">Sets</a></details></nav>
    <button>Elsewhere</button>`;
  page = new AbortController();
  closableMenus(document.querySelector('nav')!, page.signal);
});

afterEach(() => {
  page.abort();
  document.body.innerHTML = '';
});

describe('closableMenus', () => {
  it('closes on Escape and gives focus back to the menu’s button', async () => {
    document.querySelector('a')!.focus();
    await userEvent.keyboard('{Escape}');
    expect([menu().open, document.activeElement?.tagName]).toEqual([false, 'SUMMARY']);
  });

  it('closes on a click outside', () => {
    document.body.click();
    expect(menu().open).toBe(false);
  });

  it('stays open while focus moves inside it, and closes when focus moves on', () => {
    const [first, second] = document.querySelectorAll('a');
    first.focus();
    second.focus();
    expect(menu().open).toBe(true);
    document.querySelector('button')!.focus();
    expect(menu().open).toBe(false);
  });
});
