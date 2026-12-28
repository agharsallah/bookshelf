/**
 * Paint one frame: faint ring guides (neighbourhoods only), edges as bowed ink lines
 * with their relation's terminal mark, nodes by shape, then labels placed without
 * collisions in screen space. Pure with respect to its inputs: hovering redraws, it
 * never re-lays out.
 *
 * Two things dim what is not in play, and they multiply: hover (instant: a node and its
 * neighbours) and the lens (the map's filters), which cross-fades from the previous lens
 * to the next as `lensT` runs from 0 to 1.
 */
import { controlPoint, quadAt, quadTangent, toScreen, type Camera, type Point } from './geometry';
import { placeLabels, shorten, type LabelCandidate } from './labels';
import type { Layout, SimNode } from './layout';
import { RING } from './layout';
import type { GraphModel, ModelEdge, ModelNode } from './model';
import type { GraphPalette } from './palette';
import { drawGlyph } from './glyphs';
import { CONCEPT_KIND_STYLES, edgeWidth, KIND_STYLES, LINK_STYLES, PROPOSED_DASH } from './styles';

type AnyModel = GraphModel<unknown, unknown>;
type AnyNode = ModelNode<unknown>;
type AnyEdge = ModelEdge<unknown>;

/** A path drawn over the picture, hop by hop from `from` to `to`. */
export interface Trail {
  hops: readonly { id: string; from: string; to: string }[];
  /** How far it has been drawn: 0 nothing, 1 every hop. */
  t: number;
}

/** What a lens keeps lit; everything else is drawn faint. */
export interface Lens {
  nodes: ReadonlySet<string>;
  edges: ReadonlySet<string>;
}

export interface Scene {
  width: number;
  height: number;
  dpr: number;
  cam: Camera;
  model: AnyModel;
  layout: Layout;
  palette: GraphPalette;
  /** Hovered or keyboard-active node and its neighbours; everything else dims. */
  lit: ReadonlySet<string> | null;
  hoverEdge: string | null;
  selected: { kind: 'node' | 'edge'; id: string } | null;
  /** Dotted circles at each ring's radius (a neighbourhood's depth guides). */
  rings?: boolean;
  /** The map's filters; null lights everything. */
  lens?: Lens | null;
  /** The lens being faded out, and how far the fade has run (0–1). */
  lensFrom?: Lens | null;
  lensT?: number;
  /** A path to trace in the accent colour, over the edges. */
  trail?: Trail | null;
}

const DIM_NODE = 0.3;
const DIM_EDGE = 0.1;
const EDGE_ALPHA = 0.72;

function inLens(lens: Lens | null | undefined, kind: keyof Lens, id: string): number {
  return !lens || lens[kind].has(id) ? 1 : 0;
}

/** 1 when fully in play, 0 when fully dimmed; in between while a lens change fades. */
function lensLevel(s: Scene, kind: keyof Lens, id: string): number {
  const now = inLens(s.lens, kind, id);
  const t = s.lensT ?? 1;
  if (t >= 1) return now;
  const before = inLens(s.lensFrom, kind, id);
  return before + (now - before) * t;
}

function nodeLevel(s: Scene, id: string): number {
  const hover = s.lit === null || s.lit.has(id) ? 1 : 0;
  return Math.min(hover, lensLevel(s, 'nodes', id));
}

function mix(dim: number, full: number, level: number): number {
  return dim + (full - dim) * level;
}

let fonts: { read: string; ui: string } | null = null;

/** The UI's own families, read once from the tokens (they are plain names by then). */
function families(): { read: string; ui: string } {
  if (fonts) return fonts;
  const css = getComputedStyle(document.documentElement);
  fonts = {
    read: css.getPropertyValue('--font-read').trim() || 'Georgia, serif',
    ui: css.getPropertyValue('--font-ui').trim() || 'system-ui, sans-serif',
  };
  return fonts;
}

export function labelText(node: AnyNode): string {
  return node.caption ?? shorten(node.label, node.depth === 0 ? 48 : 30);
}

function labelFont(node: AnyNode, focus: boolean): string {
  const { read: FONT_READ, ui: FONT_UI } = families();
  if (focus) return `600 16px ${FONT_READ}`;
  if (node.kind === 'concept') return `italic 400 13.5px ${FONT_READ}`;
  if (node.kind === 'document') return `500 13px ${FONT_READ}`;
  return `400 11.5px ${FONT_UI}`;
}

function alpha(color: string, a: number): string {
  // Computed colours arrive as rgb()/rgba(); canvas accepts color-mix-free rgba only.
  const m = /rgba?\(([^)]+)\)/.exec(color);
  if (!m?.[1]) return color;
  const [r, g, b] = m[1].split(/[\s,/]+/).filter(Boolean);
  return `rgba(${r}, ${g}, ${b}, ${a})`;
}

function drawRings(ctx: CanvasRenderingContext2D, s: Scene) {
  if (s.rings === false) return;
  const rings = Math.max(...s.model.nodes.map((n) => n.depth), 0);
  ctx.save();
  ctx.strokeStyle = s.palette.grid;
  ctx.lineWidth = 1 / s.cam.k;
  ctx.setLineDash([2 / s.cam.k, 6 / s.cam.k]);
  for (let d = 1; d <= rings; d += 1) {
    ctx.beginPath();
    ctx.arc(0, 0, d * RING, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.restore();
}

function terminal(ctx: CanvasRenderingContext2D, edge: AnyEdge, a: Point, c: Point, b: Point, target: SimNode, k: number, color: string) {
  const style = LINK_STYLES[edge.relation];
  if (style.terminal === 'none') return;
  const size = 6 / k;
  let at: Point;
  let angle: number;
  if (style.terminal === 'equals') {
    // "Same as" is marked mid-line, where it reads as an equals sign across the edge.
    at = quadAt(a, c, b, 0.5);
    const tan = quadTangent(a, c, b, 0.5);
    angle = Math.atan2(tan.y, tan.x);
  } else {
    const len = Math.hypot(b.x - a.x, b.y - a.y) || 1;
    const t = Math.max(0.5, 1 - (target.r + 3) / len);
    at = quadAt(a, c, b, t);
    const tan = quadTangent(a, c, b, t);
    angle = Math.atan2(tan.y, tan.x);
  }
  ctx.save();
  ctx.translate(at.x, at.y);
  ctx.rotate(angle);
  ctx.setLineDash([]);
  ctx.strokeStyle = color;
  ctx.fillStyle = color;
  ctx.lineWidth = 1.5 / k;
  ctx.beginPath();
  switch (style.terminal) {
    case 'arrow':
      ctx.moveTo(-size, -size * 0.6);
      ctx.lineTo(0, 0);
      ctx.lineTo(-size, size * 0.6);
      ctx.stroke();
      break;
    case 'bar':
      ctx.moveTo(0, -size * 0.8);
      ctx.lineTo(0, size * 0.8);
      ctx.stroke();
      break;
    case 'dot':
      ctx.arc(-size * 0.3, 0, size * 0.35, 0, Math.PI * 2);
      ctx.fill();
      break;
    case 'tick':
      ctx.arc(-size * 0.4, 0, size * 0.45, 0, Math.PI * 2);
      ctx.stroke();
      break;
    case 'equals':
      ctx.moveTo(-size * 0.3, -size * 0.6);
      ctx.lineTo(-size * 0.3, size * 0.6);
      ctx.moveTo(size * 0.3, -size * 0.6);
      ctx.lineTo(size * 0.3, size * 0.6);
      ctx.stroke();
      break;
  }
  ctx.restore();
}

/** Lines stroked in one go: the map draws thousands a frame, most of them alike. */
const BATCH = 48;

/** A line with its ends found and its full look worked out, so a frame only has to draw it. */
interface Line {
  edge: AnyEdge;
  a: SimNode;
  b: SimNode;
  /** Its opacity when nothing dims it. Weak lines recede: a passing mention should not drown out a typed link. */
  opacity: number;
  width: number;
  /** Lines with the same look share a path. */
  look: string;
}

const linesOf = new WeakMap<Layout, { model: AnyModel; lines: Line[] }>();

const lookOf = (edge: AnyEdge, opacity: number, width: number) => `${edge.relation}|${edge.status}|${opacity.toFixed(2)}|${width.toFixed(1)}`;

/** The model's lines in drawing order, weakest first; ends are the layout's own nodes, which move. */
function drawnLines({ layout, model }: Scene): Line[] {
  const known = linesOf.get(layout);
  if (known?.model === model) return known.lines;
  const strongest = model.strongest || 1;
  const lines = model.edges.flatMap((edge): Line[] => {
    const a = layout.byId.get(edge.source);
    const b = layout.byId.get(edge.target);
    if (!a || !b) return [];
    const opacity = EDGE_ALPHA * (0.45 + 0.55 * Math.sqrt(Math.min(1, edge.strength / strongest)));
    const width = edgeWidth(edge.strength, model.strongest);
    return [{ edge, a, b, opacity, width, look: lookOf(edge, opacity, width) }];
  });
  lines.reverse();
  linesOf.set(layout, { model, lines });
  return lines;
}

function drawEdges(ctx: CanvasRenderingContext2D, s: Scene) {
  const k = s.cam.k;
  // A run of lines of one look is a single path. Marks at the line ends wait for their run.
  let look = '';
  let run = 0;
  let marks: (() => void)[] = [];
  const stroke = () => {
    if (run === 0) return;
    ctx.stroke();
    for (const mark of marks) mark();
    marks = [];
    run = 0;
  };
  ctx.save();
  ctx.lineCap = 'round';
  for (const line of drawnLines(s)) {
    const { edge, a, b } = line;
    const selected = s.selected?.kind === 'edge' && s.selected.id === edge.id;
    const picked = selected || s.hoverEdge === edge.id;
    const hover = s.lit === null || (s.lit.has(edge.source) && s.lit.has(edge.target)) ? 1 : 0;
    const level = picked ? 1 : Math.min(hover, lensLevel(s, 'edges', edge.id));
    const plain = level === 1 && !picked;
    const opacity = plain ? line.opacity : picked ? 1 : mix(DIM_EDGE, line.opacity, level);
    const width = line.width + (picked ? 1 : 0);
    const next = plain ? line.look : lookOf(edge, opacity, width);
    if (next !== look || run === BATCH) {
      stroke();
      if (next !== look) {
        ctx.strokeStyle = alpha(s.palette.relations[edge.relation], opacity);
        ctx.lineWidth = width / k;
        ctx.setLineDash((edge.status === 'proposed' ? PROPOSED_DASH : LINK_STYLES[edge.relation].dash).map((d) => d / k));
        look = next;
      }
      ctx.beginPath();
    }
    const c = controlPoint(a, b, edge.lane);
    ctx.moveTo(a.x, a.y);
    ctx.quadraticCurveTo(c.x, c.y, b.x, b.y);
    run += 1;
    if ((level >= 0.5 || selected) && LINK_STYLES[edge.relation].terminal !== 'none') {
      const color = alpha(s.palette.relations[edge.relation], opacity);
      marks.push(() => terminal(ctx, edge, a, c, b, b, k, color));
    }
  }
  stroke();
  ctx.restore();
}

/** The path in the highlighter's hand: each hop drawn in turn, a dot at its head. */
function drawTrail(ctx: CanvasRenderingContext2D, s: Scene) {
  const trail = s.trail;
  if (!trail || trail.hops.length === 0) return;
  const k = s.cam.k;
  const lanes = new Map(s.model.edges.map((e) => [e.id, e]));
  const reach = trail.t * trail.hops.length;
  ctx.save();
  ctx.strokeStyle = alpha(s.palette.accent, 0.9);
  ctx.fillStyle = s.palette.accent;
  ctx.lineWidth = 4 / k;
  ctx.lineCap = 'round';
  trail.hops.forEach((hop, i) => {
    const p = Math.max(0, Math.min(1, reach - i));
    const a = s.layout.byId.get(hop.from);
    const b = s.layout.byId.get(hop.to);
    const edge = lanes.get(hop.id);
    if (p === 0 || !a || !b || !edge) return;
    // The curve is defined source → target; walk it the way the path goes.
    const forward = edge.source === hop.from;
    const [src, dst] = forward ? [a, b] : [b, a];
    const c = controlPoint(src, dst, edge.lane);
    const at = (u: number) => quadAt(src, c, dst, forward ? u : 1 - u);
    ctx.beginPath();
    const start = at(0);
    ctx.moveTo(start.x, start.y);
    const steps = 24;
    for (let j = 1; j <= steps * p; j += 1) {
      const q = at(j / steps);
      ctx.lineTo(q.x, q.y);
    }
    const head = at(p);
    ctx.lineTo(head.x, head.y);
    ctx.stroke();
    if (p < 1) {
      ctx.beginPath();
      ctx.arc(head.x, head.y, 4.5 / k, 0, Math.PI * 2);
      ctx.fill();
    }
  });
  ctx.restore();
}

function nodePath(ctx: CanvasRenderingContext2D, n: SimNode) {
  const r = n.r;
  ctx.beginPath();
  switch (KIND_STYLES[n.kind].shape) {
    case 'ring':
      ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
      break;
    case 'square':
      ctx.rect(n.x - r * 0.85, n.y - r * 0.85, r * 1.7, r * 1.7);
      break;
    case 'spine':
      ctx.roundRect(n.x - r * 0.55, n.y - r * 1.2, r * 1.1, r * 2.4, r * 0.2);
      break;
    case 'diamond':
      ctx.moveTo(n.x, n.y - r);
      ctx.lineTo(n.x + r, n.y);
      ctx.lineTo(n.x, n.y + r);
      ctx.lineTo(n.x - r, n.y);
      ctx.closePath();
      break;
  }
}

function drawNodes(ctx: CanvasRenderingContext2D, s: Scene) {
  const k = s.cam.k;
  const byId = new Map<string, AnyNode>(s.model.nodes.map((n) => [n.id, n]));
  for (const sim of s.layout.nodes) {
    const node = byId.get(sim.id);
    if (!node) continue;
    const isFocus = sim.id === s.model.focus;
    const level = nodeLevel(s, sim.id);
    const dim = level < 0.5;
    const own = node.conceptKind ? s.palette.conceptKinds[node.conceptKind] : s.palette.kinds[sim.kind];
    const color = alpha(own, mix(DIM_NODE, 1, level));
    const hollow = KIND_STYLES[sim.kind].shape === 'ring' || KIND_STYLES[sim.kind].shape === 'diamond';
    ctx.save();
    nodePath(ctx, sim);
    ctx.fillStyle = hollow && !isFocus ? s.palette.paper : color;
    ctx.fill();
    ctx.lineWidth = (isFocus ? 2.5 : 2) / k;
    ctx.strokeStyle = hollow ? color : alpha(s.palette.paper, 0.9);
    ctx.stroke();
    if (node.conceptKind) drawGlyph(ctx, CONCEPT_KIND_STYLES[node.conceptKind].glyph, sim.x, sim.y, sim.r, isFocus ? s.palette.paper : color, 1.6 / k);
    if (sim.kind === 'document') {
      ctx.fillStyle = s.palette.paper;
      ctx.fillRect(sim.x - sim.r * 0.55, sim.y - sim.r * 0.55, sim.r * 1.1, 1.5 / k);
    }
    if (s.selected?.kind === 'node' && s.selected.id === sim.id) {
      ctx.beginPath();
      ctx.arc(sim.x, sim.y, sim.r + 5 / k + 2, 0, Math.PI * 2);
      ctx.strokeStyle = s.palette.accent;
      ctx.lineWidth = 2 / k;
      ctx.stroke();
    }
    if (node.more > 0 && !dim) drawMore(ctx, sim, k, s.palette.ink3);
    ctx.restore();
  }
}

/** Three small dots pointing away from the centre: "there is more this way". */
function drawMore(ctx: CanvasRenderingContext2D, n: SimNode, k: number, color: string) {
  const len = Math.hypot(n.x, n.y) || 1;
  const ux = n.x / len;
  const uy = n.y / len;
  ctx.fillStyle = color;
  for (let i = 1; i <= 3; i += 1) {
    const d = n.r + (4 + i * 3.5) / k;
    ctx.beginPath();
    ctx.arc(n.x + ux * d, n.y + uy * d, 1.1 / k, 0, Math.PI * 2);
    ctx.fill();
  }
}

function priority(node: AnyNode, s: Scene): number {
  if (node.id === s.model.focus) return 1000;
  if (s.selected?.kind === 'node' && s.selected.id === node.id) return 900;
  const lit = (s.lit?.has(node.id) ? 400 : 0) + (s.lens && inLens(s.lens, 'nodes', node.id) ? 300 : 0);
  return lit + (node.depth === 1 ? 200 : 100) + node.weight * 20 + node.degree + (node.kind === 'concept' ? 10 : 0);
}

const widths = new WeakMap<Layout, Map<string, number>>();

function drawLabels(ctx: CanvasRenderingContext2D, s: Scene) {
  // Widths measured before the web fonts arrive are the fallback's; keep them only after.
  const fontsReady = typeof document === 'undefined' || !document.fonts || document.fonts.status === 'loaded';
  const cache = (fontsReady && widths.get(s.layout)) || new Map<string, number>();
  if (fontsReady) widths.set(s.layout, cache);
  const candidates: (LabelCandidate & { node: AnyNode; text: string; font: string })[] = [];
  for (const node of s.model.nodes) {
    const sim = s.layout.byId.get(node.id);
    // Outside the lens a label is clutter: leave its room to the ones in play.
    if (!sim || lensLevel(s, 'nodes', node.id) < 0.15) continue;
    const focus = node.id === s.model.focus;
    const font = labelFont(node, focus);
    const text = labelText(node);
    const key = `${font}|${text}`;
    let width = cache.get(key);
    if (width === undefined) {
      ctx.font = font;
      width = ctx.measureText(text).width;
      cache.set(key, width);
    }
    const p = toScreen(sim, s.cam);
    candidates.push({
      id: node.id,
      x: p.x,
      y: p.y,
      r: sim.r * s.cam.k + 2,
      width,
      height: focus ? 18 : 15,
      priority: priority(node, s),
      node,
      text,
      font,
    });
  }
  const placed = placeLabels(candidates, { width: s.width, height: s.height });
  const byId = new Map(candidates.map((c) => [c.id, c]));
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';
  for (const p of placed) {
    const c = byId.get(p.id);
    if (!c) continue;
    const dim = nodeLevel(s, p.id) < 0.5;
    ctx.font = c.font;
    const y = p.y + p.height / 2;
    if (c.node.id === s.model.focus) {
      // The focus is where you are: its name is run over with the highlighter.
      ctx.fillStyle = s.palette.marker;
      ctx.beginPath();
      ctx.roundRect(p.x - 4, y - p.height / 2, c.width + 8, p.height + 1, 2);
      ctx.fill();
      ctx.fillStyle = s.palette.markerInk;
      ctx.fillText(c.text, p.x, y);
      continue;
    }
    ctx.lineWidth = 4;
    ctx.strokeStyle = alpha(s.palette.paper, 0.9);
    ctx.fillStyle = dim ? s.palette.ink3 : c.node.kind === 'node' ? s.palette.ink2 : s.palette.ink;
    ctx.strokeText(c.text, p.x, y);
    ctx.fillText(c.text, p.x, y);
  }
}

export function drawScene(ctx: CanvasRenderingContext2D, s: Scene): void {
  ctx.setTransform(s.dpr, 0, 0, s.dpr, 0, 0);
  ctx.clearRect(0, 0, s.width, s.height);
  ctx.setTransform(s.dpr * s.cam.k, 0, 0, s.dpr * s.cam.k, s.dpr * s.cam.x, s.dpr * s.cam.y);
  drawRings(ctx, s);
  drawEdges(ctx, s);
  drawTrail(ctx, s);
  drawNodes(ctx, s);
  ctx.setTransform(s.dpr, 0, 0, s.dpr, 0, 0);
  drawLabels(ctx, s);
}
