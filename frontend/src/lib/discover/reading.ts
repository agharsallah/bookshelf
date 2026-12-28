/**
 * A digest as something you leaf through: the order its papers are read in, which sheet an
 * address points at, and which papers this browser has opened.
 */
import type { DigestBody } from '../api/types/discover';
import { paperAnchor, type CardItem } from './card';

export interface ThemeGroup {
  /** null: the digest names no themes. */
  title: string | null;
  text: string | null;
  /** Numbered in reading order across the groups. */
  items: CardItem[];
  /** The theme's papers that an earlier theme already lists. */
  also: CardItem[];
}

/** The papers under their themes. One in two themes is listed once, under the first. */
export function themeGroups(items: readonly CardItem[], themes: DigestBody['themes']): ThemeGroup[] {
  const left = new Map(items.map((i) => [i.paper.id, i]));
  const numbered = new Map<string, CardItem>();
  const take = (ids: readonly string[]) =>
    ids.flatMap((id) => {
      const item = left.get(id);
      if (!item) return [];
      left.delete(id);
      const next = { ...item, rank: numbered.size + 1 };
      numbered.set(id, next);
      return [next];
    });
  const groups = themes.map((t): ThemeGroup => {
    const also = [...new Set(t.paper_ids)].flatMap((id) => numbered.get(id) ?? []);
    return { title: t.title, text: t.text, also, items: take(t.paper_ids) };
  });
  const rest = take([...left.keys()]);
  if (rest.length > 0) groups.push({ title: groups.length > 0 ? 'Also picked' : null, text: null, items: rest, also: [] });
  return groups.filter((g) => g.items.length + g.also.length > 0);
}

/** The paper a `#paper-…` address names, or null for the front page. */
export function paperOfHash(hash: string, items: readonly CardItem[]): string | null {
  return items.find((i) => `#${paperAnchor(i.paper.id)}` === hash)?.paper.id ?? null;
}

const OPENED_KEY = 'bookshelf:digest-opened';
type Store = Pick<Storage, 'getItem' | 'setItem'> | undefined;

/** Only the digest read last is kept: an older one starts unopened again. */
export function readOpened(storage: Store, runId: string): string[] {
  try {
    const kept: unknown = JSON.parse(storage?.getItem(OPENED_KEY) ?? 'null');
    if (!kept || typeof kept !== 'object' || !('run' in kept) || kept.run !== runId || !('papers' in kept) || !Array.isArray(kept.papers)) return [];
    return kept.papers.filter((id): id is string => typeof id === 'string');
  } catch {
    return [];
  }
}

export function keepOpened(storage: Store, runId: string, papers: readonly string[]): void {
  try {
    storage?.setItem(OPENED_KEY, JSON.stringify({ run: runId, papers }));
  } catch {
    // Storage blocked or full: the marks last as long as the page.
  }
}
