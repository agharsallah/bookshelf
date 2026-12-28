/**
 * The map's first layout as a job for a Web Worker (`./settle.worker`, started by `./kit`):
 * settling a whole shelf takes seconds, during which the page could not scroll or answer a
 * click. Only the fields the layout reads are sent; the marks' places come back in the
 * order they went.
 */
import type { AtlasEdge, AtlasNode } from '../../lib/api/types/graph';
import { settle } from '../graph/layout';
import type { GraphModel, ModelEdge, ModelNode } from '../graph/model';
import { createAtlasLayout, type Grouping, type LayoutEdge, type LayoutNode } from './layout';

export interface SettleRequest {
  nodes: ModelNode<LayoutNode>[];
  edges: ModelEdge<LayoutEdge>[];
  strongest: number;
  group: Grouping;
}

/** Everything `createAtlasLayout` reads, and nothing else: the rest is costly to copy. */
export function settleRequest(model: GraphModel<AtlasNode, AtlasEdge>, group: Grouping): SettleRequest {
  return {
    group,
    strongest: model.strongest,
    nodes: model.nodes.map(({ id, kind, data }) => ({
      id,
      kind,
      label: '',
      depth: 1,
      weight: 0,
      more: 0,
      degree: 0,
      data: { id: data.id, kind: data.kind, degree: data.degree, document: data.document && { id: data.document.id } },
    })),
    edges: model.edges.map(({ id, source, target, relation, status, strength }) => ({ id, source, target, relation, status, strength, lane: 0, data: null })),
  };
}

/** x, y, x, y… for each node of the request, once the layout has cooled. */
export function settledPlaces({ nodes, edges, strongest, group }: SettleRequest): Float64Array {
  const layout = createAtlasLayout({ focus: '', nodes, edges, hidden: 0, truncated: false, strongest }, new Map(), group);
  settle(layout);
  return Float64Array.from(layout.nodes.flatMap((n) => [n.x, n.y]));
}
