/**
 * The map's heading: what it shows, the view switch and the name search. Drawn before the
 * atlas arrives as well (without `onChange`, its controls wait), so the page reads at once
 * and nothing moves when the map comes in.
 */
import type { ReactNode } from 'react';
import { MODES, type LensState } from './lens';
import graph from '../graph/Graph.module.css';
import styles from './Atlas.module.css';

export interface AtlasHeadProps {
  scope: { slug: string; name: string } | null;
  lens: LensState;
  onChange?: (next: LensState) => void;
  onWholeShelf?: () => void;
  /** The line under the heading: how much of the map is in view, or that it is coming. */
  children: ReactNode;
}

export function AtlasHead({ scope, lens, onChange, onWholeShelf, children }: AtlasHeadProps) {
  return (
    <header className={styles.head}>
      <div className={styles.titleBlock}>
        <h1>{scope ? `Map of ${scope.name}` : 'Map'}</h1>
        {scope ? (
          <p className={styles.lede}>
            Only the books, papers and articles in <a href={`/collections/${scope.slug}`}>{scope.name}</a>, their chapters and the ideas they
            touch.{' '}
            <button type="button" className={styles.scopeClear} onClick={onWholeShelf} disabled={!onWholeShelf}>
              Show the whole shelf
            </button>
          </p>
        ) : (
          <p className={styles.lede}>
            Your shelf at a glance: each book, the chapters that take part in the graph, and the ideas they share. Select anything to see how it
            connects and read it in context.
          </p>
        )}
      </div>
      <div className={styles.tools}>
        <fieldset className={graph.segmented} disabled={!onChange}>
          <legend>View</legend>
          {MODES.map((m) => (
            <label key={m}>
              <input type="radio" name="mode" checked={lens.mode === m} onChange={() => onChange?.({ ...lens, mode: m })} />
              <span>{m === 'map' ? 'Map' : 'Lens'}</span>
            </label>
          ))}
        </fieldset>
        <label className={styles.search}>
          <span className={styles.srOnly}>Highlight names</span>
          <input
            type="search"
            placeholder="Highlight a name…"
            value={lens.query}
            disabled={!onChange}
            onChange={(e) => onChange?.({ ...lens, query: e.target.value })}
          />
        </label>
      </div>
      <p className={graph.count} aria-live="polite">
        {children}
      </p>
    </header>
  );
}

export const MAP_HINT = 'Select a mark or a line to see its connections. Double-click a mark to open it. Scroll to zoom, drag to move.';

/** The map's page while the atlas is on its way: the same heading, over an empty stage. */
export function AtlasLoading({ scope, lens }: Pick<AtlasHeadProps, 'scope' | 'lens'>) {
  return (
    <div className={graph.explorer} aria-busy="true">
      <AtlasHead scope={scope} lens={lens}>
        Drawing the map…
      </AtlasHead>
      <div className={styles.body}>
        <div className={graph.stage}>
          <div className={graph.canvasBox} />
          <aside className={graph.panel} aria-label="Selection">
            <p className={graph.hint}>{MAP_HINT}</p>
          </aside>
        </div>
      </div>
    </div>
  );
}
