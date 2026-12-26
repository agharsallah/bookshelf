/**
 * Search (§10, §12): the query box with what the search did, the folded search options
 * (mode and filters), grouped results and the streamed, cited answer. Before the first
 * query it offers recent searches and concepts to look up. State lives in the URL (`?q=&mode=&doc=&tag=&type=`) so
 * every search can be shared or bookmarked; `&ask=1` asks straight away (the palette's
 * "Ask" uses it) and is then dropped from the address.
 *
 * Keys: `/` focuses the query · ↓/↑ move through hits · Enter opens · Esc returns to
 * the query.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react';
import { Problem } from '../common/Problem';
import { browserApi, type ApiClient } from '../../lib/api/client';
import { plural } from '../../lib/discover/format';
import { useAnswerStream } from '../../lib/hooks/useAnswerStream';
import { useSearchResults } from '../../lib/hooks/useSearchResults';
import { AnswerPanel } from './AnswerPanel';
import { IndexStateNote } from './IndexStateNote';
import type { FilterDocument } from './Filters';
import { QueryBar } from './QueryBar';
import { loadRecent, RECENT_SEARCHES_KEY, saveRecent, type RecentEntry } from './recent';
import { Results } from './ResultList';
import { RelationsNote } from './RelationsNote';
import { buildResults, stepHit, type HitView, type ResultsView } from './results';
import { SearchOptions } from './SearchOptions';
import { SearchStart, type Suggestion } from './SearchStart';
import { useSearchKeys } from './useSearchKeys';
import { searchHref, toSearchParams, toSearchRequest, type SearchState } from './url-state';
import styles from './Search.module.css';

export interface SearchPageProps {
  initial: SearchState;
  askOnLoad?: boolean;
  documents: FilterDocument[];
  tags: string[];
  /** Concepts offered before the first query. */
  suggestions?: Suggestion[];
  /** The newest answers you saved. */
  saved?: Suggestion[];
  api?: ApiClient;
  fetch?: typeof fetch;
  /** Typing waits this long before searching. */
  debounceMs?: number;
}

export function SearchPage({ initial, askOnLoad = false, documents, tags, suggestions = [], saved = [], api = browserApi, fetch: fetchImpl, debounceMs = 300 }: SearchPageProps) {
  const [state, setState] = useState<SearchState>(initial);
  // What is actually searched: updated on every keystroke but debounced by the hook.
  const request = useMemo(() => toSearchRequest(state), [state]);
  const [typing, setTyping] = useState(false);
  const results = useSearchResults(api, request, typing ? debounceMs : 0);
  const answer = useAnswerStream(fetchImpl);
  const [recent, setRecent] = useState<RecentEntry[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState(-1);

  useEffect(() => setRecent(loadRecent(RECENT_SEARCHES_KEY)), []);

  // Keep the address in step with what is shown (replace: typing is not history).
  useEffect(() => {
    const qs = toSearchParams(state);
    const next = qs ? `/search?${qs}` : '/search';
    if (`${location.pathname}${location.search}` !== next) history.replaceState(history.state, '', next);
  }, [state]);

  const view = useMemo(() => (results.response ? buildResults(results.response) : null), [results.response]);

  const remember = useCallback(() => {
    const q = state.q.trim();
    if (q) setRecent(saveRecent(RECENT_SEARCHES_KEY, { label: q, href: searchHref(state) }));
  }, [state]);

  const ask = useCallback(() => {
    const body = toSearchRequest(state);
    if (!body) return;
    remember();
    answer.ask(body);
  }, [state, answer, remember]);

  const askedOnLoad = useRef(false);
  useEffect(() => {
    if (!askOnLoad || askedOnLoad.current) return;
    askedOnLoad.current = true;
    ask();
  }, [askOnLoad, ask]);

  const focusHit = useCallback((index: number) => {
    setActive(index);
    if (index < 0) return input.current?.focus();
    list.current?.querySelectorAll<HTMLElement>('[data-hit]')[index]?.focus();
  }, []);

  const hitCount = () => list.current?.querySelectorAll('[data-hit]').length ?? 0;

  const onInputKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown' && hitCount() > 0) {
      event.preventDefault();
      focusHit(0);
    }
  };

  const onListKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const count = hitCount();
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      focusHit(stepHit(active, event.key === 'ArrowDown' ? 1 : -1, count));
    } else if (event.key === 'Escape') {
      focusHit(-1);
    }
  };

  useSearchKeys(input);

  const onOpen = (_hit: HitView, _event: MouseEvent<HTMLAnchorElement>) => remember();
  const patch = (next: Partial<SearchState>, isTyping = false) => {
    setTyping(isTyping);
    setActive(-1);
    setState((s) => ({ ...s, ...next }));
  };

  const empty = !state.q.trim();
  const indexState = results.response?.index_state;
  const intent = results.response && results.answered?.query === request?.query ? results.response.intent : null;

  return (
    <div className={styles.search}>
      <QueryBar
        ref={input}
        query={state.q}
        intent={empty ? null : intent}
        loading={results.loading}
        asking={answer.state.phase === 'streaming'}
        onQuery={(q) => patch({ q }, true)}
        onSubmit={() => {
          patch({ q: state.q.trim() });
          remember();
        }}
        onAsk={ask}
        onKeyDown={onInputKey}
      />
      <SearchOptions state={state} documents={documents} tags={tags} onMode={(mode) => patch({ mode })} onFilters={(p) => patch(p)} />

      {answer.state.phase !== 'idle' ? (
        <AnswerPanel state={answer.state} onCancel={answer.cancel} onRetry={ask} onClose={answer.reset} api={api} />
      ) : null}

      {/* The hit list is a keyboard region: arrows move between hits, Esc returns to the query. */}
      <div ref={list} className={styles.results} onKeyDown={onListKey} onFocus={(e) => syncActive(e.target, list.current, setActive)}>
        {empty ? (
          <SearchStart recent={recent} suggestions={suggestions} saved={saved} />
        ) : results.problem ? (
          <Problem title="The search could not run." problem={results.problem} />
        ) : view && view.total === 0 && !view.resolved && (indexState === 'empty' || indexState === 'unavailable') ? (
          <IndexStateNote state={indexState} onLexical={() => patch({ mode: 'lexical' })} />
        ) : view && view.total === 0 && !view.resolved ? (
          <p className={styles.empty}>
            Nothing on the shelf matches “{state.q.trim()}”. Try other words, put an exact phrase in quotes, or clear the filters under Search options.
          </p>
        ) : view ? (
          <>
            <p className={styles.summary} aria-live="polite">
              <Summary view={view} ms={results.response?.took_ms ?? 0} />
            </p>
            <RelationsNote relations={results.response?.relations ?? []} groups={results.response?.groups ?? []} />
            <Results view={view} intent={results.response?.intent ?? 'discovery'} onOpen={onOpen} />
          </>
        ) : (
          <p className={styles.summary}>Searching…</p>
        )}
      </div>
    </div>
  );
}

function syncActive(target: EventTarget, root: HTMLElement | null, set: (i: number) => void) {
  if (!root || !(target instanceof HTMLElement) || !target.hasAttribute('data-hit')) return;
  set([...root.querySelectorAll('[data-hit]')].indexOf(target));
}

/** What was found where; papers of your digests come after the books, so this leads to them. */
function Summary({ view: { order, groups, papers, answers }, ms }: { view: ResultsView; ms: number }) {
  return (
    <>
      {order.length > 0 ? `${plural(order.length, 'match', 'matches')} in ${plural(groups.length, 'book')}, ` : null}
      {papers.length > 0 ? (
        <>
          <a href="#digest-papers">{plural(papers.length, 'paper')} from your digests</a>
          {', '}
        </>
      ) : null}
      {answers.length > 0 ? `${plural(answers.length, 'saved answer')}, ` : null}
      {ms} ms
    </>
  );
}

export default SearchPage;
