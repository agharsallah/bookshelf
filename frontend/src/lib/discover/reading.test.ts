import { describe, expect, it } from 'vitest';
import { pickItems } from './card';
import { news, paper, pick } from './fixtures';
import { digestParts, keepOpened, placeOfHash, readOpened, themeGroups } from './reading';

const items = pickItems(['a', 'b', 'c', 'd'].map((id, position) => pick({ position, paper: paper({ id }) })));
const theme = (title: string, ...paper_ids: string[]) => ({ title, text: '', paper_ids });
const shape = (groups: ReturnType<typeof themeGroups>) => groups.map((g) => [g.title, g.items.map((i) => `${i.rank}${i.paper.id}`), g.also.map((i) => i.paper.id)]);

describe('themeGroups', () => {
  it('lists every paper once, numbered as it is read, and says where a theme repeats one', () => {
    expect(shape(themeGroups(items, [theme('One', 'c', 'a'), theme('Two', 'a', 'd', 'gone'), theme('Empty', 'gone')]))).toEqual([
      ['One', ['1c', '2a'], []],
      ['Two', ['3d'], ['a']],
      ['Also picked', ['4b'], []],
    ]);
  });

  it('keeps the order of the picks without themes', () => {
    expect(shape(themeGroups(items, []))).toEqual([[null, ['1a', '2b', '3c', '4d'], []]]);
  });
});

describe('the parts of a digest', () => {
  const two = items.slice(0, 2);

  it('are the papers and the news, each with its own pages', () => {
    expect(digestParts(two, news())).toEqual({ papers: ['digest-front', 'paper-a', 'paper-b'], news: ['news', 'news-discussions', 'news-engineering'] });
    expect(digestParts(two, null).news).toEqual([]);
  });

  it('are opened by their address, and any other address is the front page', () => {
    const parts = digestParts(two, news());
    expect(placeOfHash('#paper-b', parts)).toEqual({ part: 'papers', page: 'paper-b' });
    expect(placeOfHash('#news-engineering', parts)).toEqual({ part: 'news', page: 'news-engineering' });
    for (const hash of ['#paper-z', '']) expect(placeOfHash(hash, parts)).toEqual({ part: 'papers', page: 'digest-front' });
    expect(placeOfHash('#news', digestParts(two, null)).part).toBe('papers');
  });
});

describe('opened papers', () => {
  const storage = (kept: Record<string, string> = {}) => ({ getItem: (k: string) => kept[k] ?? null, setItem: (k: string, v: string) => void (kept[k] = v) });

  it('are kept for one digest', () => {
    const store = storage();
    keepOpened(store, 'r1', ['a']);
    expect(readOpened(store, 'r1')).toEqual(['a']);
    expect(readOpened(store, 'r2')).toEqual([]);
  });

  it('survive a storage that is broken or blocked', () => {
    const blocked = { getItem: () => { throw new Error('blocked'); }, setItem: () => { throw new Error('blocked'); } };
    expect(readOpened(blocked, 'r1')).toEqual([]);
    expect(() => keepOpened(blocked, 'r1', ['a'])).not.toThrow();
    expect(readOpened({ ...storage(), getItem: () => '{"run":"r1","papers":3}' }, 'r1')).toEqual([]);
  });
});
