import { describe, expect, it } from 'vitest';
import { settle } from '../graph/layout';
import { createAtlasLayout } from './layout';
import { DEFAULT_LENS } from './lens';
import { buildAtlasModel, indexAtlas } from './model';
import { shelf } from './fixtures';
import { settledPlaces, settleRequest } from './settle';

describe('settling the map in a worker', () => {
  it.each(['free', 'book'] as const)('puts every mark where the page itself would (%s)', (group) => {
    const { model } = buildAtlasModel(indexAtlas(shelf()), DEFAULT_LENS);
    const here = createAtlasLayout(model, new Map(), group);
    settle(here);
    const places = settledPlaces(structuredClone(settleRequest(model, group)));
    expect([...places]).toEqual(here.nodes.flatMap((n) => [n.x, n.y]));
  });
});
