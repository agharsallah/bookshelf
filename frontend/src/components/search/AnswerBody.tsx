/** A written answer: its text with cite chips into the sources, then the sources themselves. */
import { useMemo } from 'react';
import { Blocks } from '../blocks';
import { collectCites } from '../../lib/contract';
import type { AnswerPayload } from '../../lib/api/types/search';
import styles from './Answer.module.css';
import { indexCites } from './cites';

export function AnswerBody({ answer }: { answer: Pick<AnswerPayload, 'blocks' | 'sources'> }) {
  const { blocks, sources } = answer;
  const index = useMemo(() => indexCites(sources, collectCites(blocks)), [sources, blocks]);
  return (
    <>
      <div className={styles.body}>
        <Blocks blocks={blocks} citeHref={index.href} citeLabel={index.label} citeTitle={index.title} />
      </div>
      {index.documents.length > 0 ? (
        <section className={styles.sources} aria-label="Sources">
          <h3>Sources</h3>
          <ul>
            {index.documents.map((doc) => (
              <li key={doc.document.id}>
                {index.documents.length > 1 ? <span className={styles.siglum}>{doc.siglum}</span> : null}
                <span className={styles.sourceTitle}>{doc.document.title}</span>
                <span className={styles.sourceCites}>
                  {doc.cites.map((c) => (
                    <a key={c.key} href={c.href} title={c.anchor}>
                      {c.label}
                    </a>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </>
  );
}
