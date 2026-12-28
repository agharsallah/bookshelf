import { render, screen } from '@testing-library/react';
import { beforeAll, describe, expect, it, vi } from 'vitest';
import type { TreeNode } from '../../lib/api/types/documents';
import { ChapterStrip } from './ChapterStrip';
import { followStrips } from './strip-link';

const unit = (anchor: string) => ({ anchor, heading: `Heading ${anchor}`, page_from: 1, page_to: 10, meta: {}, children: [] }) as unknown as TreeNode;

beforeAll(() => followStrips());

/** A strip whose chapters are 10px wide, side by side, the second one yours. */
function strip() {
  render(<ChapterStrip slug="m" units={['ch01', 'ch02', 'ch03'].map(unit)} positions={{}} current="ch02" />);
  screen.getAllByRole('listitem').forEach((li, i) => vi.spyOn(li, 'getBoundingClientRect').mockReturnValue(new DOMRect(i * 10, 0, 9, 10)));
  return screen.getByRole('link');
}

const point = (link: HTMLElement, type: string, x: number) => link.dispatchEvent(new PointerEvent(type, { bubbles: true, clientX: x }));

describe('the chapter strip as one link', () => {
  it('opens the chapter you are in, by name, until you point at another', () => {
    const link = strip();
    expect(link.textContent).toBe('Open 2 · Heading ch02');
    expect(link.getAttribute('href')).toBe('/documents/m/read/ch02');
  });

  it('leads to the chapter under the pointer, the gap after it included', () => {
    const link = strip();
    point(link, 'pointermove', 29.5);
    expect(link.getAttribute('href')).toBe('/documents/m/read/ch03');
    expect(link.title).toBe('3 · Heading ch03');
    point(link, 'pointerdown', 9.5); // a tap: no move first
    expect(link.getAttribute('href')).toBe('/documents/m/read/ch01');
  });
});
