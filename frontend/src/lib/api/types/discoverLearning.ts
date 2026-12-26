/**
 * Discover, learning: wire shapes (backend/app/schemas/discovery_learning.py; docs/DISCOVERY.md
 * §11): explanations you ask for and papers found again.
 */
import type { RenderBlock } from '../../contract';
import type { DiscoveryPaper, ExplanationRef, SelfCheck } from './discover';

export interface Explanation extends ExplanationRef {
  title: string;
  blocks: RenderBlock[];
  check: SelfCheck | null;
  basis: 'full_text' | 'abstract';
  created_at: string;
}

export const FIND_WITHIN = ['all', 'digests', 'saved'] as const;
export type FindWithin = (typeof FIND_WITHIN)[number];

export interface FoundPaper {
  paper: DiscoveryPaper;
  /** What found it; null when nothing was searched for. */
  match: 'words' | 'meaning' | 'both' | null;
}
