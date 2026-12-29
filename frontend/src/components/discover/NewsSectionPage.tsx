/** One section of the news: the headlines that matter to you, in their sources' own words. */
import type { DigestNews } from '../../lib/api/types/discover';
import { Out, Where } from './NewsLinks';
import styles from './NewsPage.module.css';

export interface NewsSectionPageProps {
  id: string;
  hidden: boolean;
  section: DigestNews['sections'][number];
}

export function NewsSectionPage({ id, hidden, section }: NewsSectionPageProps) {
  return (
    <section id={id} className={styles.section} aria-label={section.name} hidden={hidden}>
      <h2>{section.name}</h2>
      <ol className={styles.headlines}>
        {section.links.map((link) => (
          <li key={link.url}>
            <p className={styles.seen}>{link.source}</p>
            <h3>
              <Out href={link.url}>{link.title}</Out>
            </h3>
            {link.summary ? <p className={styles.summary}>{link.summary}</p> : null}
            <Where link={link} read={false} />
          </li>
        ))}
      </ol>
    </section>
  );
}
