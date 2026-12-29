/**
 * A digest you leaf through (island), in two parts: the papers, a front page and then one at a
 * time, and the news, its highlights and then one section at a time. The open part's pages have
 * tabs beside the sheet. The address follows (`#paper-…`, `#news-…`), so a link opens a page;
 * ← and → turn it, within the part.
 */
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type MouseEvent, type ReactNode } from 'react';
import { browserApi } from '../../lib/api/client';
import type { DigestNews, DigestQuestion, RunDetail } from '../../lib/api/types/discover';
import type { MarkedWord } from '../../lib/api/types/glossary';
import type { DiscoverApi } from '../../lib/discover/api';
import { paperAnchor, pickItems } from '../../lib/discover/card';
import { plural } from '../../lib/discover/format';
import { digestParts, FRONT_PAGE, keepOpened, NEWS_PAGE, placeOfHash, readOpened, sectionAnchor, themeGroups } from '../../lib/discover/reading';
import { scoreScale } from '../../lib/discover/score';
import { WordsProvider } from '../glossary/Explained';
import { shortcutApplies } from '../study/keys';
import { DigestFront } from './DigestFront';
import { DigestParts, NewsIndex, PapersIndex, type PageLink } from './DigestIndex';
import styles from './DigestReader.module.css';
import { NewsPage } from './NewsPage';
import { NewsRefresh } from './NewsRefresh';
import { NewsSectionPage } from './NewsSectionPage';
import { PaperSheet } from './PaperSheet';

export interface DigestReaderProps {
  run: Pick<RunDetail, 'id' | 'digest' | 'picks'>;
  question?: DigestQuestion | null;
  /** This digest is a record: dismissed papers stay in full. */
  keepDismissed?: boolean;
  /** Its news can be written now, or again: it is today's digest. */
  freshNews?: boolean;
  /** The glossary's words these papers use. */
  words?: readonly MarkedWord[];
  api?: DiscoverApi;
  /** Notes for the foot of the front page. */
  children?: ReactNode;
}

function onHash(changed: () => void) {
  window.addEventListener('hashchange', changed);
  return () => window.removeEventListener('hashchange', changed);
}

/** The papers this browser opened, the one on top included. */
function useOpened(runId: string, current: string | null) {
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set());
  useEffect(() => {
    setOpened((now) => {
      const next = new Set([...readOpened(globalThis.localStorage, runId), ...now, ...(current ? [current] : [])]);
      keepOpened(globalThis.localStorage, runId, [...next]);
      return next;
    });
  }, [runId, current]);
  return opened;
}

export function DigestReader({ run, question = null, keepDismissed = false, freshNews = false, words, api = browserApi, children }: DigestReaderProps) {
  const groups = useMemo(() => themeGroups(pickItems(run.picks), run.digest?.themes ?? []), [run]);
  const items = groups.flatMap((g) => g.items);
  const scale = scoreScale(items.map((i) => i.scoreParts));
  const hash = useSyncExternalStore(onHash, () => location.hash, () => '');
  const [written, setWritten] = useState<DigestNews | null>(null);
  const news = written ?? run.digest?.news ?? null;
  const refresh = (label: string) => <NewsRefresh runId={run.id} label={label} api={api} onNews={setWritten} />;
  const parts = digestParts(items, news);
  const { part, page } = placeOfHash(hash, parts);
  const pages = parts[part];
  const current = items.find((i) => paperAnchor(i.paper.id) === page)?.paper.id ?? null;
  const opened = useOpened(run.id, current);
  const [dismissed, setDismissed] = useState<ReadonlySet<string>>(new Set());
  const onDismissed = useCallback((id: string, on: boolean) => {
    setDismissed((now) => {
      if (now.has(id) === on) return now;
      const next = new Set(now);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  }, []);
  const top = useRef<HTMLDivElement>(null);
  const tabs = useRef<HTMLElement>(null);

  const at = pages.indexOf(page);
  const go = (to: string | undefined) => {
    if (!to) return;
    history.replaceState(history.state, '', to === FRONT_PAGE ? location.pathname + location.search : `#${to}`);
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    if (top.current && top.current.getBoundingClientRect().top < 0) top.current.scrollIntoView();
  };

  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.defaultPrevented || event.shiftKey || !shortcutApplies(event)) return;
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      go(pages[at + step]);
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  });

  // On a phone the tabs are a strip that scrolls sideways: keep the current one in sight.
  useEffect(() => {
    const strip = tabs.current;
    const tab = strip?.querySelector<HTMLElement>('[aria-current]');
    if (strip && tab) strip.scrollLeft = tab.offsetLeft - (strip.clientWidth - tab.offsetWidth) / 2;
  }, [page]);

  const link: PageLink = (to) => ({
    href: `#${to}`,
    'aria-current': page === to ? 'true' : undefined,
    onClick: (event: MouseEvent) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey) return;
      event.preventDefault();
      go(to);
    },
  });
  const next = pages[at + 1];
  const nextTitle = news?.sections.find((s) => sectionAnchor(s.name) === next)?.name ?? items.find((i) => paperAnchor(i.paper.id) === next)?.paper.title;
  const total = pages.length - 1;
  const place = at > 0 ? `${at} of ${total}` : plural(total, part === 'news' ? 'section' : 'paper');

  return (
    <div ref={top} className={styles.reader} data-part={part}>
      {news || (freshNews && run.digest) ? (
        <DigestParts part={part} papers={items.length} news={news} link={link}>
          {refresh('Get today’s news')}
        </DigestParts>
      ) : null}
      {news && part === 'news' ? <NewsIndex ref={tabs} news={news} link={link} /> : <PapersIndex ref={tabs} groups={groups} total={items.length} opened={opened} dismissed={dismissed} link={link} />}

      <div className={styles.desk}>
        <DigestFront id={FRONT_PAGE} hidden={page !== FRONT_PAGE} digest={run.digest} groups={groups} question={question} link={link} api={api}>
          {children}
        </DigestFront>
        {news ? (
          <NewsPage id={NEWS_PAGE} hidden={page !== NEWS_PAGE} news={news}>
            {freshNews ? refresh('Get the latest news') : null}
          </NewsPage>
        ) : null}
        {news?.sections.map((section) => {
          const id = sectionAnchor(section.name);
          return <NewsSectionPage key={id} id={id} hidden={page !== id} section={section} />;
        })}
        <WordsProvider words={words}>
          {items.map((item) => (
            <PaperSheet key={item.paper.id} item={item} scale={scale} hidden={item.paper.id !== current} keepDismissed={keepDismissed} onDismissed={onDismissed} api={api} />
          ))}
        </WordsProvider>
        <div className={styles.turn}>
          <button type="button" className="btn btn-quiet" aria-disabled={at === 0 || undefined} onClick={() => go(pages[at - 1])}>
            <span aria-hidden="true">←</span> Back
          </button>
          <p className={styles.place} role="status">
            {place}
          </p>
          {next ? (
            <button type="button" className={`btn ${styles.next}`} onClick={() => go(next)}>
              <span className={styles.nextName}>
                <span className="visually-hidden">Next: </span>
                {nextTitle}
              </span>
              <span aria-hidden="true">→</span>
            </button>
          ) : (
            <button type="button" className="btn" onClick={() => go(pages[0])}>
              {part === 'news' ? 'Highlights' : 'Front page'}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export default DigestReader;
