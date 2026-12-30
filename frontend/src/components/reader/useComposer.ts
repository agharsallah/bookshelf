/** The note composer: what is being annotated, saving it, and giving focus back when it closes. */
import { useRef, useState, type RefObject } from 'react';
import { toCodePointRange } from '../../lib/codepoints';
import type { HighlightColor } from '../../lib/contract';
import type { ComposerTarget } from '../notes/NoteComposer';
import type { useNotes } from '../notes/useNotes';
import { sourceBlock } from './dom';

export interface Composing {
  target: ComposerTarget;
  /** Open with the text field ready, not just the highlight colours. */
  compose: boolean;
}

export interface ComposerOptions {
  documentId: string;
  sourceRef: RefObject<HTMLElement | null>;
  /** Each passage's text, by anchor. */
  texts: ReadonlyMap<string, string>;
  add: ReturnType<typeof useNotes>['add'];
}

export function useComposer({ documentId, sourceRef, texts, add }: ComposerOptions) {
  const [composer, setComposer] = useState<Composing | null>(null);
  const host = useRef<HTMLDivElement>(null);

  /** Close the composer; if focus was in it (or already lost), hand it back to its block. */
  const close = () => {
    const active = window.document.activeElement;
    const lost = !active || active === window.document.body || Boolean(host.current?.contains(active));
    const block = composer && sourceRef.current ? sourceBlock(sourceRef.current, composer.target.anchor) : null;
    if (lost) block?.focus({ preventScroll: true });
    setComposer(null);
  };

  /** `raw` null: a plain highlight (no words, no model call). */
  const save = async (raw: string | null, color: HighlightColor | null) => {
    if (!composer) return;
    const { target } = composer;
    const { pane } = target;
    const text = texts.get(target.anchor) ?? '';
    const range = pane ? pane.range : target.range ? toCodePointRange(text, target.range) : null;
    const passage = pane ? pane.quote : target.range ? text.slice(target.range.start, target.range.end) : null;
    const created = await add({
      documentId,
      anchor: target.anchor,
      range,
      raw,
      color,
      passage,
      ...(pane ? { pane: { artifactId: pane.artifactId, block: pane.block, quote: pane.quote } } : {}),
    });
    if (created) {
      close();
      window.getSelection()?.removeAllRanges();
    }
  };

  return {
    composer,
    host,
    close,
    save,
    /** A selection opens the composer, and losing it closes one with nothing being written. */
    select: (target: ComposerTarget | null) =>
      setComposer((current) => (current?.compose ? current : target ? { target, compose: false } : null)),
    compose: (target: ComposerTarget) => setComposer({ target, compose: true }),
  };
}
