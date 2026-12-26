/** Server-side loading for the Discover pages and the home card (uses `serverApi`). */
import { serverApi } from '../api/server';
import type { Page } from '../api/types';
import type { RunDetail } from '../api/types/discover';
import type { JobPublic } from '../api/types/jobs';
import { getToday } from './api';

/** The home page waits this long for the digest, then goes on without it. */
export const HOME_TIMEOUT_MS = 1500;

export interface HomeDigest {
  run: RunDetail;
  /** Today's question waits for an answer. */
  asks: boolean;
}

/**
 * The newest digest for the home card, or null: no digest, no such endpoint, or an API
 * that is down or slow. Asked once (plain `fetch`, no retries), so Today never waits on it.
 */
export async function loadHomeDigest(fetchImpl: typeof fetch = fetch, timeoutMs = HOME_TIMEOUT_MS): Promise<HomeDigest | null> {
  try {
    const { run, question } = await getToday(serverApi(fetchImpl), { signal: AbortSignal.timeout(timeoutMs) });
    return run && run.picks.length > 0 ? { run, asks: question !== null && question.answer === null } : null;
  } catch {
    return null;
  }
}

/** The interests job under way when the page loads, so it is followed again. */
export async function liveTuneJob(): Promise<JobPublic | null> {
  try {
    const { items } = await serverApi().get<Page<JobPublic>>('jobs', { query: { kind: 'tune_interests', limit: 5 } });
    return items.find((j) => j.state === 'queued' || j.state === 'running') ?? null;
  } catch {
    return null;
  }
}
