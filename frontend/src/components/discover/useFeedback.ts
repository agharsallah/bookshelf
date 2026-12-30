/**
 * Save, dismiss and "more like this" on one paper. The change shows at once, the API's
 * answer replaces it, and a refusal puts back what was there and says why. While one is
 * sent the others wait: the buttons say so with `aria-disabled`, which unlike `disabled`
 * keeps the keyboard's place.
 */
import { useState } from 'react';
import type { DiscoveryPaper, FeedbackKind } from '../../lib/api/types/discover';
import { setFeedback, type DiscoverApi } from '../../lib/discover/api';
import { withFeedback } from '../../lib/discover/card';
import { problemOf } from '../../lib/api/problem';

const FAILED: Record<FeedbackKind, [on: string, off: string]> = {
  save: ['Could not save it', 'Could not take it off your saved papers'],
  dismiss: ['Could not dismiss it', 'Could not bring it back'],
  more_like_this: ['Could not note that you want more like this', 'Could not undo “More like this”'],
};

export function useFeedback(paper: Pick<DiscoveryPaper, 'id' | 'feedback'>, api: Pick<DiscoverApi, 'post' | 'delete'>) {
  const [kinds, setKinds] = useState<readonly FeedbackKind[]>(paper.feedback);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const set = async (kind: FeedbackKind, on: boolean) => {
    if (busy) return;
    const before = kinds;
    setBusy(true);
    setError(null);
    setKinds(withFeedback(before, kind, on));
    try {
      setKinds((await setFeedback(api, paper.id, kind, on)).feedback);
    } catch (problem) {
      setKinds(before);
      setError(`${FAILED[kind][on ? 0 : 1]}: ${problemOf(problem).message}`);
    } finally {
      setBusy(false);
    }
  };

  return { has: (kind: FeedbackKind) => kinds.includes(kind), set, busy, error };
}
