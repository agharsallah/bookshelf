/** The list of papers every Discover page shows (island): one card each, on one score scale. */
import { browserApi } from '../../lib/api/client';
import type { DiscoverApi } from '../../lib/discover/api';
import type { CardItem } from '../../lib/discover/card';
import { scoreScale } from '../../lib/discover/score';
import next from '../papers/next/Next.module.css';
import { PaperCard } from './PaperCard';

export interface PaperListProps {
  items: CardItem[];
  label: string;
  /** Overviews wait behind a line that opens them. */
  folded?: boolean;
  /** Dismissed papers stay in full: this list is a record. */
  keepDismissed?: boolean;
  api?: DiscoverApi;
}

export function PaperList({ items, label, folded = false, keepDismissed = false, api = browserApi }: PaperListProps) {
  const scale = scoreScale(items.map((i) => i.scoreParts));
  return (
    <ol className={next.queue} aria-label={label}>
      {items.map((item) => (
        <li key={item.paper.id}>
          <PaperCard item={item} scale={scale} folded={folded} keepDismissed={keepDismissed} api={api} />
        </li>
      ))}
    </ol>
  );
}

export default PaperList;
