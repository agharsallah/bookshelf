import { describe, expect, it, vi } from 'vitest';
import { given, pick, question, run } from './fixtures';
import { loadHomeDigest } from './server';

const answer = (body: unknown, status = 200) => vi.fn(async () => Response.json(body, { status }));

describe('loadHomeDigest', () => {
  it('returns the newest digest', async () => {
    const digest = { ...run({ state: 'done' }), picks: [pick()] };
    expect(await loadHomeDigest(answer({ run: digest, live: null, next_run_at: null, cards_due: 2, question: question() }))).toMatchObject({ run: { id: 'r1' }, asks: true });
    expect(await loadHomeDigest(answer({ run: digest, live: null, question: question({ answer: given() }) }))).toMatchObject({ asks: false });
  });

  it('is null without a digest, and when the API has no such endpoint, asked once', async () => {
    expect(await loadHomeDigest(answer({ run: null, live: run(), next_run_at: null }))).toBeNull();
    for (const status of [404, 503]) {
      const fetch = answer({}, status);
      expect(await loadHomeDigest(fetch)).toBeNull();
      expect(fetch).toHaveBeenCalledTimes(1);
    }
  });

  it('gives up on a slow API instead of holding the page', async () => {
    const never = ((_url: string, init?: RequestInit) =>
      new Promise((_, reject) => init?.signal?.addEventListener('abort', () => reject(init.signal?.reason as Error)))) as unknown as typeof fetch;
    expect(await loadHomeDigest(never, 5)).toBeNull();
  });
});
