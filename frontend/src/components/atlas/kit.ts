/** The map's `LayoutKit`s: how `GraphController` lays out, settles and frames the atlas. */
import type { AtlasEdge, AtlasNode } from '../../lib/api/types/graph';
import type { LayoutKit } from '../graph/controller';
import type { Point } from '../graph/geometry';
import type { GraphModel } from '../graph/model';
import { createAtlasLayout, fitAll, type Grouping } from './layout';
import { settleRequest } from './settle';

/** Where every mark comes to rest, or null where there are no workers (tests, old browsers). */
export function settleInWorker(model: GraphModel<AtlasNode, AtlasEdge>, group: Grouping): Promise<Map<string, Point>> | null {
  if (typeof Worker === 'undefined') return null;
  const worker = new Worker(new URL('./settle.worker.ts', import.meta.url), { type: 'module' });
  const places = new Promise<Map<string, Point>>((resolve, reject) => {
    worker.onmessage = ({ data }: MessageEvent<Float64Array>) =>
      resolve(new Map(model.nodes.map((n, i) => [n.id, { x: data[2 * i] ?? 0, y: data[2 * i + 1] ?? 0 }])));
    worker.onerror = (event) => reject(new Error(event.message || 'The map layout failed.'));
  });
  worker.postMessage(settleRequest(model, group));
  return places.finally(() => worker.terminate());
}

/** One kit per grouping, so switching back and forth is a stable identity. */
const kits = new Map<Grouping, LayoutKit>();

export function atlasKit(group: Grouping): LayoutKit {
  let kit = kits.get(group);
  if (!kit) {
    kit = {
      create: (model, known) => createAtlasLayout(model as GraphModel<AtlasNode, AtlasEdge>, known, group),
      fit: (_model, layout, width, height) => fitAll(layout, width, height),
      rings: false,
      bloom: true,
      settle: (model) => settleInWorker(model as GraphModel<AtlasNode, AtlasEdge>, group),
    };
    kits.set(group, kit);
  }
  return kit;
}
