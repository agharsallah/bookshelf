/**
 * Discover API calls for learning (docs/DISCOVERY.md §11), through an injected client: explain
 * a paper, find one again, remember it, answer the day's question, say what is wrong.
 */
import type { ApiClient } from '../api/client';
import type { Page } from '../api/types';
import type { DigestQuestion, DiscoveryPaper, ExplanationKind, GivenAnswer, ReportRef } from '../api/types/discover';
import type { Explanation, FindWithin, FoundPaper } from '../api/types/discoverLearning';
import type { JobPublic } from '../api/types/jobs';
import type { Paging } from './api';

type Get = Pick<ApiClient, 'get'>;
type Post = Pick<ApiClient, 'post'>;

const paper = (id: string) => `discovery/papers/${encodeURIComponent(id)}`;

/** The keys of a paper's texts, in `remembered` and `reports`; an explanation's is its id. */
export const OVERVIEW = 'overview';
export const CONNECTIONS = 'connections';

export function findPapers(api: Get, query: Paging & { q: string; within: FindWithin }): Promise<Page<FoundPaper>> {
  return api.get<Page<FoundPaper>>('discovery/papers', { query: { ...query } });
}

export function listExplanations(api: Get, id: string): Promise<Explanation[]> {
  return api.get<Explanation[]>(`${paper(id)}/explanations`);
}

/** Queue an explanation: its `explain_pick` job, or the live one already making it. */
export function askExplanation(api: Post, id: string, kind: ExplanationKind, question?: string): Promise<JobPublic> {
  return api.post<JobPublic>(`${paper(id)}/explanations`, question ? { kind, question } : { kind });
}

/** `key` is `OVERVIEW` or an explanation's id. */
export function setRemembered(api: Pick<ApiClient, 'post' | 'delete'>, id: string, key: string, on: boolean): Promise<DiscoveryPaper> {
  const explanation = key === OVERVIEW ? {} : { explanation_id: key };
  return on ? api.post<DiscoveryPaper>(`${paper(id)}/cards`, explanation) : api.delete<DiscoveryPaper>(`${paper(id)}/cards`, { query: explanation });
}

/** One paper as it is now. */
export function getPaper(api: Get, id: string): Promise<DiscoveryPaper> {
  return api.get<DiscoveryPaper>(paper(id));
}

/** Queue the overview (and with it the connections) or the connections to be written again. */
export function refreshPart(api: Post, id: string, part: 'overview' | 'connections'): Promise<JobPublic> {
  return api.post<JobPublic>(`${paper(id)}/refresh`, { part });
}

export function sendReport(api: Pick<ApiClient, 'put'>, id: string, report: ReportRef): Promise<DiscoveryPaper> {
  return api.put<DiscoveryPaper>(`${paper(id)}/reports`, report);
}

export function takeReportBack(api: Pick<ApiClient, 'delete'>, id: string, key: string): Promise<DiscoveryPaper> {
  return api.delete<DiscoveryPaper>(`${paper(id)}/reports/${encodeURIComponent(key)}`);
}

/** Without `answer`, today's question is skipped. */
export function giveAnswer(api: Post, question: DigestQuestion, answer?: string): Promise<GivenAnswer> {
  const { paper_id, kind, source_key } = question;
  return api.post<GivenAnswer>('discovery/answers', { paper_id, kind, source_key, ...(answer ? { answer } : {}) });
}

export function readAnswer(api: Get, id: string): Promise<GivenAnswer> {
  return api.get<GivenAnswer>(`discovery/answers/${encodeURIComponent(id)}`);
}

export function gradeAnswerAgain(api: Post, id: string): Promise<GivenAnswer> {
  return api.post<GivenAnswer>(`discovery/answers/${encodeURIComponent(id)}/grade`);
}

export const paperHref = (id: string) => `/discover/papers/${encodeURIComponent(id)}`;
