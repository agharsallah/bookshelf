/**
 * Follows a live run: asks how it is doing every two seconds while the page is visible, and
 * keeps the last answer when one is lost. `now` moves with each answer, for times and rates.
 */
import { useEffect, useState } from 'react';
import type { RunProgress } from '../../lib/api/types/discover';
import { getProgress, type DiscoverApi } from '../../lib/discover/api';
import { isLive } from '../../lib/discover/run';

export const POLL_MS = 2000;

export function useRunProgress(api: Pick<DiscoverApi, 'get'>, given: RunProgress | null) {
  const [run, setRun] = useState(given);
  const [now, setNow] = useState(() => Date.now());
  const id = isLive(run) ? (run?.id ?? null) : null;

  useEffect(() => {
    if (!id) return;
    const gone = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const ask = async () => {
      if (!document.hidden) {
        try {
          const latest = await getProgress(api, id, { signal: gone.signal });
          if (!gone.signal.aborted) setRun(latest);
        } catch {
          // The last answer stays on the page; the next one may arrive.
        }
      }
      if (gone.signal.aborted) return;
      setNow(Date.now());
      timer = setTimeout(() => void ask(), POLL_MS);
    };
    timer = setTimeout(() => void ask(), 0);
    return () => {
      gone.abort();
      clearTimeout(timer);
    };
  }, [api, id]);

  return { run, setRun, now };
}
