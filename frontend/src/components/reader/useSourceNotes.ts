/** The notes as the page paints them: on the text, by passage, and over the pane. */
import { useMemo, useRef } from 'react';
import type { NoteDetail } from '../../lib/api/types/notes';
import { toUtf16Range } from '../../lib/codepoints';
import { isUnder } from '../../lib/documents/tree';
import { groupMarks, notedBlocks, type MarksByAnchor } from './marks';
import { chapterOf, type useContinuous } from './useContinuous';

export function useSourceNotes(
  all: NoteDetail[],
  unit: string,
  added: ReturnType<typeof useContinuous>['chapters'],
  texts: ReadonlyMap<string, string>,
) {
  const inChapter = useMemo(() => all.filter((n) => isUnder(n.anchor, unit)), [all, unit]);
  // Ranges are code points on the wire and UTF-16 offsets in the DOM (lib/codepoints).
  const onText = useMemo(
    () =>
      all
        .filter((n) => n.target === 'source' && (isUnder(n.anchor, unit) || chapterOf(added, n.anchor)))
        .map((n) => (n.range ? { ...n, range: toUtf16Range(texts.get(n.anchor) ?? '', n.range) } : n)),
    [all, unit, added, texts],
  );
  // Notes on the distillation and summary are painted over the pane (paneMarks.ts).
  const onPane = useMemo(() => inChapter.filter((n) => n.target !== 'source' && !n.detached), [inChapter]);
  // An unchanged passage keeps its marks object, so its block does not render again.
  const cache = useRef<MarksByAnchor>(new Map());
  const marks = useMemo(() => {
    cache.current = groupMarks(onText, cache.current);
    return cache.current;
  }, [onText]);
  const blockNotes = useMemo(() => notedBlocks(onText), [onText]);
  return { inChapter, onPane, marks, blockNotes };
}
