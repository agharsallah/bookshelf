/**
 * How Discover says things: dates, a paper's place and signals, and links to other sites.
 * Dates from the API are plain days, so they are read and written in UTC.
 */
import type { DiscoveryPaper, PaperSignals } from '../api/types/discover';

const count = new Intl.NumberFormat('en');

/** "1 paper", "1,204 papers". */
export function plural(n: number, one: string, many = `${one}s`): string {
  return `${count.format(n)} ${n === 1 ? one : many}`;
}

function day(iso: string, options: Intl.DateTimeFormatOptions): string {
  const at = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  return Number.isNaN(at.getTime()) ? iso : at.toLocaleDateString('en-GB', { ...options, timeZone: 'UTC' });
}

/** "23 December 2026". */
export const longDay = (iso: string) => day(iso, { day: 'numeric', month: 'long', year: 'numeric' });
/** "Wednesday 23 December". */
export const weekDay = (iso: string) => day(iso, { weekday: 'long', day: 'numeric', month: 'long' });

/** "Digest of Wednesday 23 December", or "More papers, …" for a "Find more" run. */
export function runName(run: { run_date: string; sequence: number }): string {
  const again = run.sequence > 1 ? ` (${run.sequence})` : '';
  return run.sequence === 0 ? `Digest of ${weekDay(run.run_date)}` : `More papers${again}, ${weekDay(run.run_date)}`;
}

/** When the next digest comes, in the server's zone; null when the daily run is off. */
export function nextRunText(at: string | null, now = new Date()): string | null {
  if (!at) return null;
  const next = new Date(at);
  if (Number.isNaN(next.getTime())) return null;
  if (next.getTime() <= now.getTime() + 60_000) return 'The next digest is due now.';
  const time = next.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
  const midnight = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((midnight(next) - midnight(now)) / 86_400_000);
  const when = days === 0 ? 'today' : days === 1 ? 'tomorrow' : `on ${next.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })}`;
  return `The next digest comes ${when} at ${time}.`;
}

/** An address from a feed, only when it is a web page; anything else is not a link. */
export function externalUrl(url: string | null | undefined): string | null {
  if (!url || !URL.canParse(url)) return null;
  const parsed = new URL(url);
  return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.href : null;
}

/** "NeurIPS (peer reviewed), 12 December 2026". */
export function placeLine(paper: Pick<DiscoveryPaper, 'venue' | 'peer_reviewed' | 'published_on'>): string {
  const venue = paper.venue ? `${paper.venue}${paper.peer_reviewed ? ' (peer reviewed)' : ''}` : paper.peer_reviewed ? 'Peer reviewed' : null;
  return [venue, longDay(paper.published_on)].filter(Boolean).join(', ');
}

/** The numbers known for a paper, each as a short phrase. */
export function signalFacts(s: PaperSignals): string[] {
  const facts: string[] = [];
  if (s.citations !== null) facts.push(plural(s.citations, 'citation'));
  if (s.citations_per_month !== null && s.citations !== 0) facts.push(`${count.format(s.citations_per_month)} a month`);
  if (s.citation_percentile !== null && s.citation_percentile > 0) {
    const share = Math.min(99, Math.floor(s.citation_percentile * 100 + 1e-6));
    if (share > 0) facts.push(`cited more than ${share}% of similar papers`);
  }
  if (s.upvotes !== null) facts.push(`${plural(s.upvotes, 'upvote')} on Hugging Face`);
  if (s.stars !== null) facts.push(plural(s.stars, 'GitHub star'));
  return facts;
}
