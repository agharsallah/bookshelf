/** The small facts about a paper that its card and its sheet both show: kind, title, numbers, links. */
import type { DiscoveryPaper } from '../../lib/api/types/discover';
import type { CardItem, Mark } from '../../lib/discover/card';
import { externalUrl, signalFacts } from '../../lib/discover/format';
import styles from './Discover.module.css';

function OutsideLink({ url, children }: { url: string | null; children: string }) {
  const href = externalUrl(url);
  return href ? (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  ) : null;
}

export function PaperTitle({ paper }: { paper: Pick<DiscoveryPaper, 'title' | 'url'> }) {
  return externalUrl(paper.url) ? <OutsideLink url={paper.url}>{paper.title}</OutsideLink> : paper.title;
}

export function Marks({ marks }: { marks: readonly Mark[] }) {
  if (marks.length === 0) return null;
  return (
    <ul className={styles.marks} aria-label="Kind of paper">
      {marks.map((m) => (
        <li key={m.label} data-tone={m.tone} title={m.hint}>
          {m.label}
        </li>
      ))}
    </ul>
  );
}

export function Facts({ paper }: { paper: Pick<DiscoveryPaper, 'signals'> }) {
  const facts = signalFacts(paper.signals);
  if (facts.length === 0) return null;
  return (
    <ul className={styles.facts} aria-label="In numbers">
      {facts.map((fact) => (
        <li key={fact}>{fact}</li>
      ))}
    </ul>
  );
}

export function PaperLinks({ item, paper }: { item: Pick<CardItem, 'delivered'>; paper: Pick<DiscoveryPaper, 'code_url' | 'project_url' | 'pdf_url'> }) {
  return (
    <p className={styles.links}>
      <OutsideLink url={paper.code_url}>Code</OutsideLink>
      <OutsideLink url={paper.project_url}>Project page</OutsideLink>
      <OutsideLink url={paper.pdf_url}>PDF</OutsideLink>
      {item.delivered ? <a href={item.delivered.href}>{item.delivered.label}</a> : null}
    </p>
  );
}
