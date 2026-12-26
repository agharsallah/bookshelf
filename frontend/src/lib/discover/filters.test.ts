import { describe, expect, it } from 'vitest';
import { bestHref, findHref, pageLinks, paging, parseBest, parseFind, parsePage, parseSearch, periodName, runsHref } from './filters';

const params = (qs: string) => new URLSearchParams(qs);

describe('the best-of filters', () => {
  it('reads period, topic and page from the URL, and writes them back', () => {
    const filters = parseBest(params('months=6&topic=LLM+agents&page=3'));
    expect(filters).toEqual({ months: 6, topic: 'LLM agents', page: 3 });
    expect(bestHref(filters)).toBe('/discover/best?months=6&topic=LLM+agents&page=3');
  });

  it('falls back to a year, every topic, page one for anything else', () => {
    expect(parseBest(params('months=5&topic=%20&page=-1'))).toEqual({ months: 12, topic: null, page: 1 });
    expect(bestHref({ months: 12, topic: null, page: 1 })).toBe('/discover/best');
  });

  it('never asks for a topic longer than the API takes', () => {
    expect(parseBest(params(`topic=${'x'.repeat(200)}`)).topic).toHaveLength(80);
  });

  it('names periods as people do', () => {
    expect([1, 3, 6, 12, 24].map(periodName)).toEqual(['month', '3 months', '6 months', 'year', '2 years']);
  });
});

describe('searching and paging', () => {
  it('keeps the search across pages', () => {
    expect(parseSearch(params('q=%20agents%20&page=2'))).toEqual({ q: 'agents', page: 2 });
    expect(runsHref('agents & tools', 2)).toBe('/discover/runs?q=agents+%26+tools&page=2');
    expect(runsHref('')).toBe('/discover/runs');
  });

  it('reads only whole pages from one up', () => {
    expect(['2', '0', '1.5', 'x', '1e3', ''].map((p) => parsePage(params(`page=${p}`)))).toEqual([2, 1, 1, 1, 1, 1]);
    expect(paging(3)).toEqual({ limit: 20, offset: 40 });
  });

  it('links the pages beside this one, only where there are some', () => {
    const to = (p: number) => `?${p}`;
    expect(pageLinks(20, 1, to)).toBeNull();
    expect(pageLinks(45, 1, to)).toEqual({ label: '1 to 20 of 45', previous: null, next: '?2' });
    expect(pageLinks(45, 3, to)).toEqual({ label: '41 to 45 of 45', previous: '?2', next: null });
    expect(pageLinks(45, 9, to)).toMatchObject({ previous: '?1', next: null });
  });
});

describe('the filters for finding a paper', () => {
  it('reads what to look for and where, and writes them back', () => {
    const filters = parseFind(params('q=memory&within=saved&page=2'));
    expect(filters).toEqual({ q: 'memory', within: 'saved', page: 2 });
    expect(findHref(filters)).toBe('/discover/find?q=memory&within=saved&page=2');
  });

  it('looks everywhere for any other place', () => {
    expect(parseFind(params('within=moon')).within).toBe('all');
    expect(findHref({ q: '', within: 'all', page: 1 })).toBe('/discover/find');
  });
});
