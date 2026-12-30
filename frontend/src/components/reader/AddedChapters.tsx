/** The chapters continuous reading has added below the one you opened. */
import { Fragment } from 'react';
import { pageMarkers } from '../../lib/documents/tree';
import { marksFor, type MarksByAnchor } from './marks';
import styles from './Reader.module.css';
import { SourceBlock } from './SourceBlock';
import type { useContinuous } from './useContinuous';

export const TOO_LONG = 'This chapter is very long; only its first 2,000 blocks are shown.';

export interface AddedChaptersProps {
  chapters: ReturnType<typeof useContinuous>['chapters'];
  marks: MarksByAnchor;
  /** Passages with a note on the whole block. */
  blockNotes: ReadonlySet<string>;
}

export function AddedChapters({ chapters, marks, blockNotes }: AddedChaptersProps) {
  return chapters.map((chapter) => {
    const pages = pageMarkers(chapter.flat);
    return (
      <Fragment key={chapter.unit.anchor}>
        <h2 className={styles.continued}>{chapter.unit.heading ?? chapter.unit.anchor}</h2>
        {chapter.flat.map(({ node }, i) => (
          <SourceBlock
            key={node.anchor}
            node={node}
            marks={marksFor(marks, node.anchor)}
            page={pages[i] ?? null}
            hasBlockNote={blockNotes.has(node.anchor)}
            level={node.depth - chapter.unit.depth}
          />
        ))}
        {chapter.truncated ? <p className={styles.notice}>{TOO_LONG}</p> : null}
      </Fragment>
    );
  });
}
