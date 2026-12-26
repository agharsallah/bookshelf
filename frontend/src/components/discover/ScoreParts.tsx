/**
 * "Why this score": the parts of a Discover score as bars on the page's shared scale,
 * each named and explained. The numbers are text, so the list reads without the bars.
 */
import { leadingTerms, points, scoreParts, scoreText } from '../../lib/discover/score';
import next from '../papers/next/Next.module.css';

export function ScoreParts({ parts, score, scale }: { parts: Record<string, number>; score: number; scale: number }) {
  const terms = scoreParts(parts, scale);
  if (terms.length === 0) return null;
  const lead = leadingTerms(terms);
  const diverging = terms.some((t) => t.lowers);
  const bar = (length: number, lowers: boolean) =>
    diverging ? { [lowers ? 'insetInlineEnd' : 'insetInlineStart']: '50%', inlineSize: `${length * 50}%` } : { insetInlineStart: 0, inlineSize: `${length * 100}%` };
  return (
    <details className={next.why}>
      <summary>
        <span className={next.whyLabel}>Why this score</span>
        <span className={next.whyScore}>{scoreText(score)}</span>
        {lead.length ? <span className={next.whyLead}>mostly {lead.map((t) => t.name.toLowerCase()).join(' and ')}</span> : null}
      </summary>
      <dl className={next.terms} data-diverging={diverging ? '' : undefined}>
        {terms.map((t) => (
          <div key={t.key} className={next.term}>
            <dt>
              {t.name}
              {t.explain ? <span className={next.termHint}>{t.explain}</span> : null}
            </dt>
            <dd className={next.termBar} aria-hidden="true">
              <span className={next.termTrack}>
                <span className={next.termFill} data-lowers={t.lowers ? '' : undefined} style={bar(t.length, t.lowers)} />
              </span>
            </dd>
            <dd className={next.termValue}>{points(t.value)}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
