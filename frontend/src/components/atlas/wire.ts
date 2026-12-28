/**
 * `GET /graph/atlas` as it is sent, and back to the `Atlas` the map works with. The map
 * has thousands of lines, so the response names their ends by position in `nodes` and
 * leaves out every field at its default; here they get their ids and defaults back.
 */
import type { Atlas, AtlasEdge, AtlasNode } from '../../lib/api/types/graph';

type Sparse<T, Required extends keyof T> = Pick<T, Required> & Partial<Omit<T, Required>>;

export type WireNode = Sparse<AtlasNode, 'id' | 'kind' | 'label'>;

export type WireEdge = Sparse<Omit<AtlasEdge, 'src' | 'dst' | 'concepts'>, 'id' | 'relation' | 'weight'> & {
  src: number;
  dst: number;
  concepts?: number[];
};

export interface WireAtlas {
  nodes: WireNode[];
  edges: WireEdge[];
  truncated: boolean;
}

const NODE_DEFAULTS = {
  sublabel: null,
  document: null,
  anchor: null,
  blurb: null,
  concept_kind: null,
  ordinal: 0,
  degree: 0,
  books: 0,
  passages: 0,
} satisfies Partial<AtlasNode>;

export function decodeAtlas({ nodes: sent, edges, truncated }: WireAtlas): Atlas {
  const nodes = sent.map((n): AtlasNode => ({ ...NODE_DEFAULTS, ...n }));
  const id = (position: number) => nodes[position]?.id ?? '';
  return {
    nodes,
    truncated,
    edges: edges.map((e) => ({
      id: e.id,
      src: id(e.src),
      dst: id(e.dst),
      relation: e.relation,
      weight: e.weight,
      evidence_count: e.evidence_count ?? 0,
      status: e.status ?? 'accepted',
      edge_ids: e.edge_ids ?? [],
      evidence: e.evidence ?? [],
      concepts: e.concepts?.map(id) ?? [],
    })),
  };
}
