import { describe, expect, it } from 'vitest';
import type { DocumentDetail, TreeNode } from '../../lib/api/types/documents';
import type { SkillPublic } from '../../lib/api/types/skills';
import { overviewOf, unitName, type OverviewData } from './overview';

const chapter = (anchor: string, heading: string): TreeNode =>
  ({ id: anchor, anchor, kind: 'chapter', heading, meta: {}, children: [], page_start: 1, page_end: 9 }) as unknown as TreeNode;

const quiz = { name: 'make-quiz', scope: 'chapter', job_kind: 'derive', artifact_type: 'quiz', narrate: false } as unknown as SkillPublic;

function data(doc: Partial<DocumentDetail> = {}, over: Partial<OverviewData> = {}): OverviewData {
  return {
    doc: {
      id: 'd1',
      slug: 'systems',
      title: 'Systems',
      kind: 'pdf',
      genre: 'book',
      status: 'parsed',
      page_count: 120,
      counts: { figures: 1, notes: 2 },
      outline_override: null,
      ...doc,
    } as DocumentDetail,
    tree: { nodes: [chapter('ch01', 'Stocks'), chapter('ch02', 'Flows')] } as OverviewData['tree'],
    artifacts: [],
    jobs: [],
    skills: [quiz],
    reading: [],
    collection: null,
    ...over,
  };
}

describe('overviewOf', () => {
  it('describes a parsed book nobody has opened', () => {
    const view = overviewOf(data());
    expect(view.units.map((u) => u.anchor)).toEqual(['ch01', 'ch02']);
    expect(view.first?.anchor).toBe('ch01');
    expect(view).toMatchObject({ parsed: true, started: false, editable: true, distilled: false, composed: false });
    expect(view.facts).toContain('120 pages, 1 figure, 2 notes');
    expect(view.chapterDerive).toEqual([quiz]);
  });

  it('makes nothing from an outline still waiting for review', () => {
    const view = overviewOf(data({ status: 'needs_review' }));
    expect(view.needsReview).toBe(true);
    expect(view.chapterDerive).toEqual([]);
    expect(view.documentDerive).toEqual([]);
  });

  it('cannot edit the outline before parsing, or of a book that is not a PDF', () => {
    expect(overviewOf(data({ status: 'parsing' }))).toMatchObject({ parsed: false, editable: false });
    expect(overviewOf(data({ kind: 'epub' })).editable).toBe(false);
  });

  it('keeps the collection in the reader links', () => {
    expect(overviewOf(data()).readAt('ch02')).toBe('/documents/systems/read/ch02');
    const collection = { slug: 'thinking' } as OverviewData['collection'];
    expect(overviewOf(data({}, { collection })).readAt('ch02')).toBe('/documents/systems/read/ch02?collection=thinking');
  });
});

describe('unitName', () => {
  it('names a chapter by its label and heading, front matter by its heading alone', () => {
    expect(unitName(chapter('ch02', 'Flows'))).toMatch(/2 · Flows$/);
    expect(unitName({ ...chapter('ch00', 'Preface'), meta: { front_matter: true } } as TreeNode)).toBe('Preface');
  });
});
