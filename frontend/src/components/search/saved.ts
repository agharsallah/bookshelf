/** The answers you keep: API calls (docs/ARCHITECTURE.md), and where one lives. */
import type { ApiClient } from '../../lib/api/client';
import type { Page } from '../../lib/api/types';
import type { ReportRef } from '../../lib/api/types/discover';
import type { AnswerPayload, SavedAnswer } from '../../lib/api/types/search';

const path = (id: string) => `search/answers/${encodeURIComponent(id)}`;

export const savedAnswerHref = (id: string) => `/answers/${encodeURIComponent(id)}`;

export function saveAnswer(api: Pick<ApiClient, 'post'>, question: string, { blocks, sources, model }: AnswerPayload): Promise<SavedAnswer> {
  return api.post<SavedAnswer>('search/answers', { question, blocks, sources, model });
}

export function listAnswers(api: Pick<ApiClient, 'get'>, query: { limit: number; offset?: number }): Promise<Page<SavedAnswer>> {
  return api.get<Page<SavedAnswer>>('search/answers', { query });
}

export function getAnswer(api: Pick<ApiClient, 'get'>, id: string): Promise<SavedAnswer> {
  return api.get<SavedAnswer>(path(id));
}

/** `null` takes the mark back. */
export function markAnswer(api: Pick<ApiClient, 'put'>, id: string, mark: Pick<ReportRef, 'problem' | 'note'> | null): Promise<SavedAnswer> {
  return api.put<SavedAnswer>(`${path(id)}/mark`, mark ?? { problem: null });
}

export async function forgetAnswer(api: Pick<ApiClient, 'delete'>, id: string): Promise<void> {
  await api.delete<unknown>(path(id));
}
