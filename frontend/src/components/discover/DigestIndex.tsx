/** The two parts of a digest, and the index beside each: every page has a tab. */
import type { MouseEvent, ReactNode, Ref } from 'react';
import type { DigestNews } from '../../lib/api/types/discover';
import { paperAnchor } from '../../lib/discover/card';
import { plural } from '../../lib/discover/format';
import { FRONT_PAGE, NEWS_PAGE, sectionAnchor, type Part, type ThemeGroup } from '../../lib/discover/reading';
import styles from './DigestReader.module.css';

export type PageLink = (to: string) => { href: string; 'aria-current': 'true' | undefined; onClick: (event: MouseEvent) => void };

/** `children` stand where the news would be when there is none. */
export function DigestParts({ part, papers, news, link, children }: { part: Part; papers: number; news: DigestNews | null; link: PageLink; children?: ReactNode }) {
  const headlines = news?.sections.reduce((n, s) => n + s.links.length, 0) ?? 0;
  const parts = [
    { key: 'papers', name: 'Papers', page: FRONT_PAGE, note: `${plural(papers, 'paper')} picked for you` },
    ...(news ? [{ key: 'news', name: 'News', page: NEWS_PAGE, note: headlines > 0 ? `${plural(headlines, 'headline')} on software and AI` : 'Software and AI' }] : []),
  ];
  return (
    <nav className={styles.parts} aria-label="Parts of this digest">
      {parts.map(({ key, name, page, note }) => (
        <a key={key} data-part={key} {...link(page)} aria-current={part === key ? 'true' : undefined}>
          <strong>{name}</strong>
          <span>{note}</span>
        </a>
      ))}
      {news ? null : (
        <div className={styles.noNews}>
          <strong>News</strong>
          {children}
        </div>
      )}
    </nav>
  );
}

export interface PapersIndexProps {
  ref: Ref<HTMLElement>;
  groups: readonly ThemeGroup[];
  total: number;
  opened: ReadonlySet<string>;
  dismissed: ReadonlySet<string>;
  link: PageLink;
}

export function PapersIndex({ ref, groups, total, opened, dismissed, link }: PapersIndexProps) {
  return (
    <nav ref={ref} className={styles.tabs} aria-label="In this digest">
      <a className={styles.tab} data-front="" {...link(FRONT_PAGE)}>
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
                {...link(paperAnchor(item.paper.id))}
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
          {opened.size} of {total} opened
        </span>
      </p>
    </nav>
  );
}

export function NewsIndex({ ref, news, link }: { ref: Ref<HTMLElement>; news: DigestNews; link: PageLink }) {
  return (
    <nav ref={ref} className={styles.tabs} aria-label="In the news">
      <a className={styles.tab} data-front="" {...link(NEWS_PAGE)}>
        <span className={styles.name}>Highlights</span>
      </a>
      <div className={styles.group}>
        <p className={styles.theme}>Headlines</p>
        {news.sections.map((section) => (
          <a key={section.name} className={styles.tab} data-section="" {...link(sectionAnchor(section.name))}>
            <span className={styles.name}>{section.name}</span>
            <span className={styles.count} aria-label={plural(section.links.length, 'headline')}>
              {section.links.length}
            </span>
          </a>
        ))}
      </div>
    </nav>
  );
}
