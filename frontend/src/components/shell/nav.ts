/**
 * The site's information structure, as the masthead shows it: Today, then a few groups
 * named for what you come to do, each opening a menu of its pages. The Workshop group
 * (review, pipeline) shows only in workshop mode and carries live counts. The command
 * palette finds the same pages by name, so a page is listed here and nowhere else.
 */
import type { ApiClient } from '../../lib/api/client';
import type { Page } from '../../lib/api/types';
import type { JobPublic } from '../../lib/api/types/jobs';
import { collectionParam } from '../collections/path';
import { countQueue } from '../review/api';

export interface NavItem {
  href: string;
  label: string;
  /** One short line on what the page is for, shown in the menu. */
  hint: string;
  /** Other paths that belong to this item (a concept page belongs to Concepts). */
  also?: string[];
  /** Pages under another item's paths that belong to this one (a paper's pages under /documents). */
  claims?: RegExp;
  /** Which live status the item wears, filled in by the browser after load. */
  count?: 'review' | 'pipeline';
}

export interface NavGroup {
  label: string;
  /** One item is a plain link; more open a menu. */
  items: readonly NavItem[];
  workshop?: boolean;
  /** The menu also holds the reading / workshop switch. */
  modeSwitch?: boolean;
}

export const NAV: readonly NavGroup[] = [
  { label: 'Today', items: [{ href: '/', label: 'Today', hint: 'Reviews due and the book to pick up' }] },
  {
    label: 'Library',
    items: [
      { href: '/library', label: 'Full library', hint: 'Every book, article and paper', also: ['/documents'] },
      { href: '/papers', label: 'Papers', hint: 'Cards, claims and what to read next', claims: /^\/documents\/[^/]+\/paper(\/|$)/ },
      { href: '/collections', label: 'Collections', hint: 'Reading paths you put together' },
      { href: '/discover', label: 'Discover', hint: 'New papers that match your interests' },
    ],
  },
  {
    label: 'Explore',
    items: [
      { href: '/search', label: 'Search', hint: 'Find a passage, or ask for a cited answer' },
      { href: '/graph', label: 'Concepts', hint: 'The ideas, people and terms in your books', also: ['/concepts'] },
      { href: '/glossary', label: 'Glossary', hint: 'Hard words from your papers, made easy' },
      { href: '/map', label: 'Map', hint: 'How books and ideas connect' },
      { href: '/pills', label: 'Pills', hint: 'One idea at a time, in a few minutes' },
    ],
  },
  {
    label: 'You',
    modeSwitch: true,
    items: [
      { href: '/you', label: 'Reading statistics', hint: 'Time, progress and what you remember' },
      { href: '/you/badges', label: 'Badges', hint: 'What your reading has earned', claims: /^\/you\/badges(\/|$)/ },
      { href: '/settings', label: 'Settings', hint: 'Theme, reader and pipeline choices' },
    ],
  },
  {
    label: 'Workshop',
    workshop: true,
    items: [
      { href: '/review', label: 'Review', hint: 'Drafts waiting for your approval', count: 'review' },
      { href: '/pipeline', label: 'Pipeline', hint: 'Jobs running, queued and failed', count: 'pipeline' },
    ],
  },
];

/** Every page in the navigation, in order; the workshop's only when asked for. */
export function navPages(workshop: boolean): NavItem[] {
  return NAV.filter((group) => workshop || !group.workshop).flatMap((group) => group.items);
}

const ALL_PAGES = navPages(true);

/**
 * The path the masthead marks: a document reached from a collection (`?collection=`)
 * belongs to Collections, not the Library.
 */
export function navPath(url: Pick<URL, 'pathname' | 'searchParams'>): string {
  const collection = collectionParam(url.searchParams);
  return collection && url.pathname.startsWith('/documents/') ? `/collections/${collection}` : url.pathname;
}

/** Whether `path` is inside the item: its own path or one it owns, never "/" by prefix. */
export function isCurrent(item: Pick<NavItem, 'href' | 'also' | 'claims'>, path: string): boolean {
  if (item.claims?.test(path)) return true;
  if (ALL_PAGES.some((other) => other.href !== item.href && other.claims?.test(path))) return false;
  const under = (base: string) => (base === '/' ? path === '/' : path === base || path.startsWith(`${base}/`));
  return [item.href, ...(item.also ?? [])].some(under);
}

/** Whether `path` is on one of the group's pages. */
export function isCurrentGroup(group: Pick<NavGroup, 'items'>, path: string): boolean {
  return group.items.some((item) => isCurrent(item, path));
}

export interface NavCounts {
  /** Drafts and flagged artifacts waiting for review. */
  review: number;
  /** Jobs queued or running now. */
  active: number;
  /** Jobs that failed and were not retried. */
  failed: number;
}

export async function loadNavCounts(api: ApiClient): Promise<NavCounts> {
  const jobs = (state: string) => api.get<Page<JobPublic>>('jobs', { query: { state, limit: 1 } }).then((page) => page.total);
  const [review, queued, running, failed] = await Promise.all([countQueue(api), jobs('queued'), jobs('running'), jobs('failed')]);
  return { review, active: queued + running, failed };
}

/** What the pipeline dot says: busy beats broken beats quiet. */
export function pipelineSignal(counts: Pick<NavCounts, 'active' | 'failed'>): { state: 'busy' | 'failed' | 'idle'; label: string } {
  if (counts.active > 0) return { state: 'busy', label: `${counts.active} ${counts.active === 1 ? 'job' : 'jobs'} in progress` };
  if (counts.failed > 0) return { state: 'failed', label: `${counts.failed} failed ${counts.failed === 1 ? 'job' : 'jobs'}` };
  return { state: 'idle', label: 'Nothing running' };
}
