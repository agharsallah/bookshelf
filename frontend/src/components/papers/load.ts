/**
 * Server-side loading for the paper pages (frontmatter only: uses `serverApi`). The
 * page loads the paper and your ratings once; each tab view loads what it shows.
 */
import type { Page } from '../../lib/api/types';
import type { ArtifactListItem } from '../../lib/api/types/artifacts';
import type { JobPublic } from '../../lib/api/types/jobs';
import type { PaperDetail, PaperRatingPublic } from '../../lib/api/types/papers';
import { serverApi } from '../../lib/api/server';
import { getArtifacts, getOutline } from '../../lib/documents/server';
import { getPaper, listRatings } from '../../lib/papers/api';
import { passageUnitsOf, type PassageUnit } from '../guide/passage';
import { holdOf, type Hold } from './hold';
import { readinessOf, type PaperTab } from './tabs';

export interface PaperPageData {
  paper: PaperDetail;
  ratings: PaperRatingPublic[];
}

/** The paper (404 unless the document is a paper) and every rating of it. */
export async function loadPaper(ref: string): Promise<PaperPageData> {
  const paper = await getPaper(serverApi(), ref);
  const ratings = await listRatings(serverApi(), paper.slug);
  return { paper, ratings };
}

/** Where a cite can open in place: every section of the paper, numbered as in the paper. */
export async function passageUnits(slug: string): Promise<PassageUnit[]> {
  return passageUnitsOf((await getOutline(slug)).nodes);
}

/** Every version of one paper artifact type (the tab picks which to show). */
export function paperArtifacts(documentId: string, type: ArtifactListItem['type']): Promise<ArtifactListItem[]> {
  return getArtifacts(documentId, { type });
}

/** The paper's recent jobs, to follow one already under way; best effort. */
export async function recentJobs(documentId: string): Promise<JobPublic[]> {
  try {
    return (await serverApi().get<Page<JobPublic>>('jobs', { query: { document_id: documentId, limit: 50 } })).items;
  } catch {
    return [];
  }
}

/** What keeps an empty tab from being made, or null when it shows something or can be. */
export async function tabHold(paper: PaperDetail, tab: PaperTab): Promise<Hold | null> {
  if (readinessOf(tab, paper.artifacts) !== 'missing') return null;
  if (paper.status === 'needs_review' || !tab.fromDistillations) return holdOf(tab, { status: paper.status, distilled: false, live: false });
  const count = async (path: string, query: Record<string, string>) =>
    (await serverApi().get<Page<unknown>>(path, { query: { document_id: paper.id, limit: 1, ...query } })).total;
  const [distillations, queued, running] = await Promise.all([
    count('artifacts', { type: 'chapter_distillation', body: 'false' }),
    count('jobs', { state: 'queued' }),
    count('jobs', { state: 'running' }),
  ]);
  return holdOf(tab, { status: paper.status, distilled: distillations > 0, live: queued + running > 0 });
}
