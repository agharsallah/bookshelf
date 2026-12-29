/**
 * Discover API calls (docs/DISCOVERY.md §7), through an injected client: `serverApi()` in
 * page frontmatter, `browserApi` in islands, a fake in tests.
 */
import type { ApiClient, RequestOptions } from '../api/client';
import type { Page } from '../api/types';
import type {
  DiscoverToday,
  DiscoveryPaper,
  FeedbackKind,
  Interests,
  InterestsPublic,
  ProvenPaper,
  RunDetail,
  RunProgress,
  RunSummary,
} from '../api/types/discover';
import type { JobPublic } from '../api/types/jobs';

type Reader = Pick<ApiClient, 'get'>;
/** What the Discover islands need of a client. */
export type DiscoverApi = Pick<ApiClient, 'get' | 'post' | 'put' | 'patch' | 'delete'>;

export interface Paging {
  limit: number;
  offset: number;
}

const paper = (id: string) => `discovery/papers/${encodeURIComponent(id)}`;

export function getToday(api: Reader, options: Pick<RequestOptions, 'signal'> = {}): Promise<DiscoverToday> {
  return api.get<DiscoverToday>('discovery/today', options);
}

export function listRuns(api: Reader, query: Paging & { q?: string }): Promise<Page<RunSummary>> {
  return api.get<Page<RunSummary>>('discovery/runs', { query: { ...query } });
}

export function getRun(api: Reader, id: string): Promise<RunDetail> {
  return api.get<RunDetail>(`discovery/runs/${encodeURIComponent(id)}`);
}

/** What a run is doing now: small, asked every few seconds. */
export function getProgress(api: Reader, id: string, options: Pick<RequestOptions, 'signal'> = {}): Promise<RunProgress> {
  return api.get<RunProgress>(`discovery/runs/${encodeURIComponent(id)}/progress`, options);
}

/** Start the day's digest or find more; a live run comes back as it is, a failed one resumes. */
export function startRun(api: Pick<ApiClient, 'post'>): Promise<RunProgress> {
  return api.post<RunProgress>('discovery/runs');
}

/** Queue only the news of today's digest: its `refresh_news` job, or the live one. */
export function refreshNews(api: Pick<ApiClient, 'post'>, id: string): Promise<JobPublic> {
  return api.post<JobPublic>(`discovery/runs/${encodeURIComponent(id)}/news`);
}

export function listProven(api: Reader, query: Paging & { months: number; topic?: string }): Promise<Page<ProvenPaper>> {
  return api.get<Page<ProvenPaper>>('discovery/proven', { query: { ...query } });
}

export function listSaved(api: Reader, query: Paging): Promise<Page<DiscoveryPaper>> {
  return api.get<Page<DiscoveryPaper>>('discovery/saved', { query: { ...query } });
}

export function setFeedback(api: Pick<ApiClient, 'post' | 'delete'>, id: string, kind: FeedbackKind, on: boolean): Promise<DiscoveryPaper> {
  return on ? api.post<DiscoveryPaper>(`${paper(id)}/feedback`, { kind }) : api.delete<DiscoveryPaper>(`${paper(id)}/feedback/${kind}`);
}

/** Put the paper on the shelf: its `paper_fetch` job. 409 when it is there already. */
export function deepRead(api: Pick<ApiClient, 'post'>, id: string): Promise<JobPublic> {
  return api.post<JobPublic>(`${paper(id)}/shelf`);
}

export function getInterests(api: Reader): Promise<InterestsPublic> {
  return api.get<InterestsPublic>('discovery/interests');
}

export function saveInterests(api: Pick<ApiClient, 'patch'>, interests: Partial<Interests>): Promise<InterestsPublic> {
  return api.patch<InterestsPublic>('discovery/interests', { interests });
}

export function tuneInterests(api: Pick<ApiClient, 'post'>): Promise<JobPublic> {
  return api.post<JobPublic>('discovery/interests/tune');
}

export function acceptProposal(api: Pick<ApiClient, 'post'>): Promise<InterestsPublic> {
  return api.post<InterestsPublic>('discovery/interests/proposal/accept');
}

export async function dropProposal(api: Pick<ApiClient, 'delete'>): Promise<void> {
  await api.delete<unknown>('discovery/interests/proposal');
}
