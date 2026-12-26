/**
 * Filters and pages of the Discover lists, kept in the URL so every view can be shared:
 * `/discover/best?months=&topic=&page=`, `/discover/runs?q=&page=`, `/discover/saved?page=`,
 * `/discover/find?q=&within=&page=`.
 */
import { PROVEN_MONTHS, type ProvenMonths } from '../api/types/discover';
import { FIND_WITHIN, type FindWithin } from '../api/types/discoverLearning';

export const PAGE_SIZE = 20;
export const DEFAULT_MONTHS: ProvenMonths = 12;
const MAX_TOPIC = 80;
const MAX_QUERY = 200;

export interface BestFilters {
  months: ProvenMonths;
  topic: string | null;
  page: number;
}

function href(path: string, params: Record<string, string | null>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value) query.set(key, value);
  const qs = query.toString();
  return qs ? `${path}?${qs}` : path;
}

const pageParam = (page: number) => (page > 1 ? String(page) : null);

/** 1 and up; anything else is the first page. */
export function parsePage(params: URLSearchParams): number {
  const raw = params.get('page') ?? '';
  return /^[1-9]\d{0,4}$/.test(raw) ? Number(raw) : 1;
}

export function parseBest(params: URLSearchParams): BestFilters {
  const months = Number(params.get('months'));
  const topic = params.get('topic')?.trim().slice(0, MAX_TOPIC);
  return {
    months: PROVEN_MONTHS.find((m) => m === months) ?? DEFAULT_MONTHS,
    topic: topic || null,
    page: parsePage(params),
  };
}

export function bestHref(f: BestFilters): string {
  return href('/discover/best', { months: f.months === DEFAULT_MONTHS ? null : String(f.months), topic: f.topic, page: pageParam(f.page) });
}

export function parseSearch(params: URLSearchParams): { q: string; page: number } {
  return { q: (params.get('q') ?? '').trim().slice(0, MAX_QUERY), page: parsePage(params) };
}

export interface FindFilters {
  q: string;
  within: FindWithin;
  page: number;
}

export function parseFind(params: URLSearchParams): FindFilters {
  const within = params.get('within');
  return { ...parseSearch(params), within: FIND_WITHIN.find((w) => w === within) ?? 'all' };
}

export const findHref = (f: FindFilters) => href('/discover/find', { q: f.q, within: f.within === 'all' ? null : f.within, page: pageParam(f.page) });

export const runsHref = (q: string, page = 1) => href('/discover/runs', { q, page: pageParam(page) });
export const savedHref = (page = 1) => href('/discover/saved', { page: pageParam(page) });

/** The API's paging for a page number. */
export const paging = (page: number) => ({ limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE });

export interface PageLinks {
  /** "21 to 40 of 97". */
  label: string;
  previous: string | null;
  next: string | null;
}

/** Null when everything fits on one page, or this page is past the end. */
export function pageLinks(total: number, page: number, to: (page: number) => string): PageLinks | null {
  if (total <= PAGE_SIZE) return null;
  const first = (page - 1) * PAGE_SIZE + 1;
  if (first > total) return { label: `Nothing on this page: there are ${total} in all`, previous: to(1), next: null };
  const last = Math.min(total, page * PAGE_SIZE);
  return { label: `${first} to ${last} of ${total}`, previous: page > 1 ? to(page - 1) : null, next: last < total ? to(page + 1) : null };
}

/** "month", "3 months", "year", "2 years". */
export function periodName(months: number): string {
  if (months === 1) return 'month';
  if (months === 12) return 'year';
  return months % 12 === 0 ? `${months / 12} years` : `${months} months`;
}
