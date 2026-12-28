/**
 * A digest you leaf through (island): its front page, then one paper at a time, with every
 * paper's tab in view beside the sheet. The address follows (`#paper-…`), so a link opens a
 * paper; ← and → turn the page.
 */
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type MouseEvent, type ReactNode } from 'react';
import { browserApi } from '../../lib/api/client';
import type { DigestQuestion, RunDetail } from '../../lib/api/types/discover';
import type { MarkedWord } from '../../lib/api/types/glossary';
import type { DiscoverApi } from '../../lib/discover/api';
import { paperAnchor, pickItems, type CardItem } from '../../lib/discover/card';
import { keepOpened, paperOfHash, readOpened, themeGroups } from '../../lib/discover/reading';
import { scoreScale } from '../../lib/discover/score';
import { WordsProvider } from '../glossary/Explained';
import { shortcutApplies } from '../study/keys';
import { DigestFront } from './DigestFront';
import styles from './DigestReader.module.css';
import { PaperSheet } from './PaperSheet';

export interface DigestReaderProps {
  run: Pick<RunDetail, 'id' | 'digest' | 'picks'>;
  question?: DigestQuestion | null;
  /** This digest is a record: dismissed papers stay in full. */
  keepDismissed?: boolean;
  /** The glossary's words these papers use. */
  words?: readonly MarkedWord[];
  api?: DiscoverApi;
  /** Notes for the foot of the front page. */
  children?: ReactNode;
}

const FRONT_ID = 'digest-front';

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

export function DigestReader({ run, question = null, keepDismissed = false, words, api = browserApi, children }: DigestReaderProps) {
  const groups = useMemo(() => themeGroups(pickItems(run.picks), run.digest?.themes ?? []), [run]);
  const items = groups.flatMap((g) => g.items);
  const scale = scoreScale(items.map((i) => i.scoreParts));
  const hash = useSyncExternalStore(onHash, () => location.hash, () => '');
  const current = paperOfHash(hash, items);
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

  // 0 is the front page.
  const at = items.findIndex((i) => i.paper.id === current) + 1;
  const go = (to: number) => {
    if (to < 0 || to > items.length) return;
    const item = items[to - 1];
    history.replaceState(history.state, '', item ? `#${paperAnchor(item.paper.id)}` : location.pathname + location.search);
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    if (top.current && top.current.getBoundingClientRect().top < 0) top.current.scrollIntoView();
  };

  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.defaultPrevented || event.shiftKey || !shortcutApplies(event)) return;
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      go(at + step);
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  });

  // On a phone the tabs are a strip that scrolls sideways: keep the current one in sight.
  useEffect(() => {
    const strip = tabs.current;
    const tab = strip?.querySelector<HTMLElement>('[aria-current]');
    if (strip && tab) strip.scrollLeft = tab.offsetLeft - (strip.clientWidth - tab.offsetWidth) / 2;
  }, [at]);

  const link = (to: number, item: CardItem | null) => ({
    href: item ? `#${paperAnchor(item.paper.id)}` : `#${FRONT_ID}`,
    'aria-current': at === to ? ('true' as const) : undefined,
    onClick: (event: MouseEvent) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey) return;
      event.preventDefault();
      go(to);
    },
  });
  const nextItem = items[at];

  return (
    <div ref={top} className={styles.reader}>
      <nav ref={tabs} className={styles.tabs} aria-label="In this digest">
        <a className={styles.tab} data-front="" {...link(0, null)}>
          <span className={styles.name}>Front page</span>
        </a>
        {groups.map((group, g) =>
          group.items.length === 0 ? null : (
            <div key={g} className={styles.group}>
              {group.title ? <p className={styles.theme}>{group.title}</p> : null}
              {group.items.map((item) => (
                <a
                  key={item.paper.id}
                  className={styles.tab}
                  title={item.paper.title}
                  data-opened={opened.has(item.paper.id) ? '' : undefined}
                  data-dismissed={dismissed.has(item.paper.id) ? '' : undefined}
                  {...link(item.rank ?? 0, item)}
                >
                  <span className={styles.number} data-tone={item.marks[0]?.tone}>
                    {item.rank}
                  </span>
                  <span className={styles.name}>{item.paper.title}</span>
                  {opened.has(item.paper.id) ? <span className="visually-hidden">, opened</span> : null}
                  {dismissed.has(item.paper.id) ? <span className="visually-hidden">, dismissed</span> : null}
                </a>
              ))}
            </div>
          ),
        )}
        <p className={styles.key}>
          <span>
            <i data-tone="new" /> New
          </span>
          <span>
            <i data-tone="proven" /> Proven
          </span>
          <span>
            {opened.size} of {items.length} opened
          </span>
        </p>
      </nav>

      <div className={styles.desk}>
        <DigestFront id={FRONT_ID} hidden={at !== 0} digest={run.digest} groups={groups} question={question} link={link} api={api}>
          {children}
        </DigestFront>
        <WordsProvider words={words}>
          {items.map((item) => (
            <PaperSheet key={item.paper.id} item={item} scale={scale} hidden={item.paper.id !== current} keepDismissed={keepDismissed} onDismissed={onDismissed} api={api} />
          ))}
        </WordsProvider>
        <div className={styles.turn}>
          <button type="button" className="btn btn-quiet" aria-disabled={at === 0 || undefined} onClick={() => go(at - 1)}>
            <span aria-hidden="true">←</span> Back
          </button>
          <p className={styles.place} role="status">
            {at === 0 ? `${items.length} papers` : `${at} of ${items.length}`}
          </p>
          {nextItem ? (
            <button type="button" className={`btn ${styles.next}`} onClick={() => go(at + 1)}>
              <span className={styles.nextName}>
                <span className="visually-hidden">Next: </span>
                {nextItem.paper.title}
              </span>
              <span aria-hidden="true">→</span>
            </button>
          ) : (
            <button type="button" className="btn" onClick={() => go(0)}>
              Front page
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export default DigestReader;
