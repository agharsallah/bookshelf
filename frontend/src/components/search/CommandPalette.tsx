/**
 * The command palette, open: jump to a page, a book, a chapter or a concept as you type,
 * or hand the words to Search or Ask. A combobox over a listbox: ↑/↓ move, Enter opens,
 * Esc closes. `./palette-trigger` opens it (⌘K / Ctrl-K, or the masthead's button) and
 * `./open-palette` mounts it.
 */
import { navigate } from 'astro:transitions/client';
import { useEffect, useReducer, useRef, type KeyboardEvent } from 'react';
import { browserApi, type ApiClient } from '../../lib/api/client';
import type { SuggestResponse } from '../../lib/api/types/search';
import { isWorkshop } from '../../lib/workshop';
import { navPages } from '../shell/nav';
import { activeItem, buildItems, closedPalette, pageItems, paletteReducer, recentItems, type PaletteItem, type PaletteKind } from './palette';
import { loadRecent, RECENT_SEARCHES_KEY } from './recent';
import styles from './Palette.module.css';

const KIND_LABELS: Record<PaletteKind, string> = {
  page: 'Page',
  document: 'Book',
  chapter: 'Chapter',
  concept: 'Concept',
  search: 'Search',
  ask: 'Ask',
  recent: 'Recent',
};

export interface CommandPaletteProps {
  onClose: () => void;
  api?: ApiClient;
  navigate?: (href: string) => void;
  debounceMs?: number;
}

function go(href: string) {
  void navigate(href);
}

const recent = () => [...recentItems(loadRecent(RECENT_SEARCHES_KEY)), ...pageItems('', navPages(isWorkshop()))];

export function CommandPalette({ onClose, api = browserApi, navigate = go, debounceMs = 120 }: CommandPaletteProps) {
  const [state, dispatch] = useReducer(paletteReducer, null, () => paletteReducer(closedPalette, { type: 'open', recent: recent() }));
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => input.current?.focus(), []);

  const { query } = state;
  useEffect(() => {
    const q = query.trim();
    if (!q) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      const suggest = await api
        .get<SuggestResponse>('search/suggest', { query: { q: q.slice(0, 100), limit: 10 }, signal: controller.signal })
        .then((response) => response.items)
        .catch(() => []);
      if (controller.signal.aborted) return;
      dispatch({ type: 'results', query, items: [...pageItems(q, navPages(isWorkshop())), ...buildItems(q, suggest)] });
    }, debounceMs);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [api, query, debounceMs]);

  const choose = (item: PaletteItem | undefined) => {
    if (!item) return;
    onClose();
    navigate(item.href);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      dispatch({ type: 'move', delta: event.key === 'ArrowDown' ? 1 : -1 });
    } else if (event.key === 'Enter') {
      event.preventDefault();
      // Until the matches arrive the list still answers the previous query.
      if (!state.loading) choose(activeItem(state));
    } else if (event.key === 'Escape') {
      event.preventDefault();
      onClose();
    } else if (event.key === 'Tab') {
      event.preventDefault();
    }
  };

  const active = activeItem(state);
  return (
    <div className={styles.backdrop} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={styles.dialog} role="dialog" aria-modal="true" aria-label="Jump to">
        <input
          ref={input}
          className={styles.input}
          role="combobox"
          aria-expanded="true"
          aria-controls="palette-list"
          aria-activedescendant={active ? `palette-${active.id}` : undefined}
          aria-autocomplete="list"
          placeholder="A page, a book, a chapter, a concept, or a question"
          value={state.query}
          onChange={(e) => dispatch({ type: 'query', query: e.target.value, recent: recent() })}
          onKeyDown={onKeyDown}
          autoComplete="off"
          spellCheck={false}
        />
        <ul id="palette-list" className={styles.list} role="listbox" aria-label="Destinations" aria-busy={state.loading}>
          {state.items.map((item, i) => (
            <li
              key={item.id}
              id={`palette-${item.id}`}
              role="option"
              aria-selected={i === state.active}
              className={styles.option}
              data-kind={item.kind}
              onMouseMove={() => i !== state.active && dispatch({ type: 'point', index: i })}
              onClick={() => choose(item)}
            >
              <span className={styles.kind}>{KIND_LABELS[item.kind]}</span>
              <span className={styles.label}>{item.label}</span>
              {item.detail ? <span className={styles.detail}>{item.detail}</span> : null}
            </li>
          ))}
        </ul>
        {state.items.length === 0 ? (
          <p className={styles.hint}>{state.query.trim() ? 'Looking…' : 'Type to find a page, a book, a chapter or a concept.'}</p>
        ) : null}
        <p className={styles.keys} aria-hidden="true">
          ↑↓ to move, Enter to open, Esc to close
        </p>
      </div>
    </div>
  );
}
