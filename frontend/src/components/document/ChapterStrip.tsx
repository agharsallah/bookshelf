/**
 * The book as a strip of chapters (chapter-strip.ts): widths by pages, ink for what
 * you have read, the highlighter on the chapter you are in. A segment can be a few
 * pixels wide, too small to be a link of its own, so one link lies over the whole strip:
 * it opens the chapter you point at (strip-link.ts, run by the layout), or the one you
 * are in when reached with the keyboard. Static markup: it needs no hydration.
 */
import type { ReadingPosition, TreeNode } from '../../lib/api/types/documents';
import { segmentText, segmentTitle, stripSegments } from './chapter-strip';
import styles from './ChapterStrip.module.css';

export interface ChapterStripProps {
  slug: string;
  units: TreeNode[];
  positions: Record<string, ReadingPosition>;
  /** The chapter to mark as where you are. */
  current?: string | null;
  size?: 'sm' | 'lg';
  label?: string;
  /** The collection the page was reached from, kept in each reader link. */
  collection?: string | null;
}

export function ChapterStrip({ slug, units, positions, current = null, size = 'sm', label = 'Chapters and how far you have read them', collection = null }: ChapterStripProps) {
  const segments = stripSegments(slug, units, positions, current, collection);
  if (segments.length === 0) return null;
  const here = segments.find((s) => s.current) ?? segments[0];
  return (
    <div className={styles.frame} data-size={size} data-chapter-strip>
      <ol className={styles.strip} aria-label={label}>
        {segments.map((s) => (
          <li
            key={s.anchor}
            className={styles.segment}
            style={{ flexGrow: s.share }}
            data-href={s.href}
            data-title={segmentTitle(s)}
            data-current={s.current ? '' : undefined}
            data-front={s.front ? '' : undefined}
            data-finished={s.finished ? '' : undefined}
          >
            <span className={styles.fill} style={{ inlineSize: `${Math.round(s.progress * 100)}%` }} aria-hidden="true" />
            <span className="visually-hidden">{segmentText(s)}</span>
          </li>
        ))}
      </ol>
      <a className={styles.open} href={here?.href}>
        <span className="visually-hidden">Open {here?.title}</span>
      </a>
    </div>
  );
}

export default ChapterStrip;
