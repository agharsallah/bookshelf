/**
 * The book page's data: one load, then everything the page says about the book worked out
 * from it (where you are, what each chapter has produced, what can still be made). The page
 * and its parts only lay it out.
 */
import { serverApi } from '../../lib/api/server';
import type { Page } from '../../lib/api/types';
import { KIND_LABELS, type DocumentDetail, type ReadingPosition, type TreeNode } from '../../lib/api/types/documents';
import type { JobPublic } from '../../lib/api/types/jobs';
import type { SkillPublic } from '../../lib/api/types/skills';
import { anchorLabel } from '../../lib/anchors';
import { chapterStatus, madeIndex, type ChapterStatus } from '../../lib/documents/artifacts';
import { bookProgress, continueTarget, positionsByUnit } from '../../lib/documents/reading';
import { getArtifacts, getDocument, getOutline } from '../../lib/documents/server';
import { availableMaterials, type AvailableMaterial } from '../../lib/documents/study';
import { defaultUnit, readingUnits } from '../../lib/documents/tree';
import { collectionOf, type CollectionContext } from '../collections/load';
import { inCollection } from '../collections/path';
import { plural } from '../library/spine';
import { deriveSkills, madeKey } from './jobs';
import { outlineFromTree } from './outline-model';

export interface OverviewData {
  doc: DocumentDetail;
  tree: Awaited<ReturnType<typeof getOutline>>;
  artifacts: Awaited<ReturnType<typeof getArtifacts>>;
  jobs: JobPublic[];
  skills: SkillPublic[];
  reading: ReadingPosition[];
  collection: CollectionContext | null;
}

/** `collection`: the one the page was reached from (`?collection=`), kept in every reader link. */
export async function loadOverview(ref: string, collection: string | null): Promise<OverviewData> {
  const doc = await getDocument(ref);
  const [tree, artifacts, jobs, skills, reading, found] = await Promise.all([
    getOutline(doc.slug),
    // What exists per chapter and which study material is ready; no body is shown here.
    getArtifacts(doc.id, { body: false }),
    serverApi().get<Page<JobPublic>>('jobs', { query: { document_id: doc.id, limit: 20 } }),
    // The catalogue only adds the study-material actions; the page works without it.
    serverApi()
      .get<SkillPublic[]>('skills')
      .catch(() => []),
    // Progress only adds "continue reading"; the page works without it.
    serverApi()
      .get<ReadingPosition[]>(`documents/${encodeURIComponent(doc.slug)}/reading`)
      .catch(() => []),
    collectionOf(collection, doc.id),
  ]);
  return { doc, tree, artifacts, jobs: jobs.items, skills, reading, collection: found };
}

const UNPARSED = new Set(['registered', 'parsing', 'parse_failed']);

function factsOf(doc: DocumentDetail): string {
  return [
    KIND_LABELS[doc.kind],
    doc.page_count ? `${doc.page_count} pages` : null,
    doc.counts.figures ? plural(doc.counts.figures, 'figure') : null,
    doc.counts.notes ? plural(doc.counts.notes, 'note') : null,
  ]
    .filter(Boolean)
    .join(', ');
}

/** A chapter by its label and heading: "Chapter 3 · Feedback". */
export function unitName(unit: TreeNode): string {
  return [unit.meta.front_matter ? null : anchorLabel(unit.anchor), unit.heading].filter(Boolean).join(' · ');
}

export function overviewOf(data: OverviewData) {
  const { doc, tree, artifacts, skills, reading, collection } = data;
  const units = readingUnits(tree.nodes);
  const statuses: Record<string, ChapterStatus> = Object.fromEntries(units.map((u) => [u.anchor, chapterStatus(artifacts, u.anchor)]));
  const positions = positionsByUnit(reading, units);
  const parsed = !UNPARSED.has(doc.status);
  const needsReview = doc.status === 'needs_review';
  // Study material waits for a confirmed outline: it reads the chapters as parsed.
  const chapterDerive = needsReview ? [] : deriveSkills(skills, 'chapter', doc.genre);
  const documentDerive = needsReview ? [] : deriveSkills(skills, 'document', doc.genre);
  const chapterStudy: Record<string, AvailableMaterial[]> = Object.fromEntries(
    units.map((u) => [u.anchor, availableMaterials(doc.slug, artifacts, u.anchor)] as const).filter(([, found]) => found.length > 0),
  );
  const trail = collection?.slug ?? null;
  return {
    ...data,
    units,
    statuses,
    parsed,
    needsReview,
    first: defaultUnit(units),
    positions,
    resume: continueTarget(reading, units),
    progress: bookProgress(reading, units),
    started: Object.keys(positions).length > 0,
    chapterDerive,
    documentDerive,
    made: madeIndex(artifacts, [...chapterDerive, ...documentDerive], madeKey),
    listenable: skills.some((s) => s.narrate),
    distilled: Object.values(statuses).some((s) => s.distillation === 'approved'),
    editable: doc.kind === 'pdf' && parsed,
    outline: doc.outline_override && doc.outline_override.length > 0 ? doc.outline_override : outlineFromTree(tree.nodes, doc.page_count),
    facts: factsOf(doc),
    composed: artifacts.some((a) => a.type === 'reading_edition' && a.review === 'approved' && a.anchor === null),
    study: availableMaterials(doc.slug, artifacts),
    chapterStudy,
    trail,
    readAt: (anchor: string) => inCollection(`/documents/${doc.slug}/read/${anchor}`, trail),
  };
}

export type Overview = ReturnType<typeof overviewOf>;
