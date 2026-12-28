import { describe, expect, it } from 'vitest';
import { shelf, wire } from './fixtures';
import { decodeAtlas } from './wire';

describe('decodeAtlas', () => {
  it('gives every line its ends, shared ideas and defaults back', () => {
    const atlas = shelf();
    expect(decodeAtlas(JSON.parse(JSON.stringify(wire(atlas))))).toEqual(atlas);
  });
});
