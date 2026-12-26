/**
 * A digest run in plain words: where it is, read from its summary and the job stream (a
 * run is three jobs in a row, each naming the run in its payload), what a missing source
 * costs, and what became of the papers it found.
 */
import type { DiscoveryStage, RunCounts, RunSummary } from '../api/types/discover';
import type { JobKind, JobPublic, QueueStatus } from '../api/types/jobs';
import { describeJob } from '../jobs/progress';

export const runHref = (id: string) => `/discover/runs/${encodeURIComponent(id)}`;

export type WorkStage = Exclude<DiscoveryStage, 'done'>;

export const RUN_STAGES: readonly { stage: WorkStage; kind: JobKind; label: string }[] = [
  { stage: 'collect', kind: 'discovery_collect', label: 'Looking for new papers' },
  { stage: 'rank', kind: 'discovery_rank', label: 'Choosing the best ones' },
  { stage: 'write', kind: 'discovery_write', label: 'Reading them and writing the digest' },
];

const stageIndex = (stage: DiscoveryStage) => RUN_STAGES.findIndex((s) => s.stage === stage);

export type RunView =
  | { phase: 'idle' }
  /** `note`: why it is not moving (a paused queue, no worker), else null. */
  | { phase: 'live'; stage: WorkStage; note: string | null }
  | { phase: 'failed'; error: string }
  /** It ended while this page was open: there is something to load. */
  | { phase: 'finished' }
  /** It ended and chose no paper. */
  | { phase: 'empty' };

export const isLive = (run: Pick<RunSummary, 'state'> | null): boolean => run?.state === 'queued' || run?.state === 'running';

/** One line of a job's error, short enough to show. */
export function shortError(error: string | null | undefined): string {
  const line = error?.split('\n').find((l) => l.trim())?.trim() ?? '';
  return line.length > 200 ? `${line.slice(0, 199)}…` : line || 'It stopped without saying why.';
}

/**
 * The job furthest along in this run. A failed job counts only when it is the run's own or
 * from a later stage: after "Try again" the stream still holds the attempt that failed.
 */
function currentJob(run: RunSummary, jobs: Readonly<Record<string, JobPublic>>): { job: JobPublic; at: number } | null {
  let best: { job: JobPublic; at: number } | null = null;
  for (const job of Object.values(jobs)) {
    const at = RUN_STAGES.findIndex((s) => s.kind === job.kind);
    if (at < 0 || job.payload?.run_id !== run.id) continue;
    const lost = job.state === 'failed' || job.state === 'skipped';
    if (lost && job.id !== run.job_id && at <= stageIndex(run.stage)) continue;
    if (!best || at > best.at || (at === best.at && job.created_at > best.job.created_at)) best = { job, at };
  }
  return best;
}

export function runView(run: RunSummary | null, jobs: Readonly<Record<string, JobPublic>> = {}, queue: QueueStatus | null = null, now = Date.now()): RunView {
  if (!run) return { phase: 'idle' };
  if (run.state === 'done') return run.counts.picked === 0 ? { phase: 'empty' } : { phase: 'finished' };
  if (run.state === 'failed') return { phase: 'failed', error: shortError(run.error) };
  const current = currentJob(run, jobs);
  const from = Math.max(0, stageIndex(run.stage));
  if (!current || current.at < from) return { phase: 'live', stage: RUN_STAGES[from]?.stage ?? 'collect', note: null };
  const { job, at } = current;
  if (job.state === 'failed') return { phase: 'failed', error: shortError(job.error) };
  if (job.state === 'skipped') return { phase: 'failed', error: 'It was cancelled.' };
  // A finished stage hands over to the next, whose job may not be on the stream yet.
  const next = job.state === 'done' ? RUN_STAGES[at + 1] : RUN_STAGES[at];
  if (!next) return { phase: 'finished' };
  const progress = describeJob(job, now, queue);
  return { phase: 'live', stage: next.stage, note: job.state === 'queued' ? progress.text : null };
}

export interface StageStep {
  stage: WorkStage;
  label: string;
  state: 'done' | 'now' | 'next';
}

export function stageSteps(stage: WorkStage): StageStep[] {
  const at = stageIndex(stage);
  return RUN_STAGES.map((s, i) => ({ stage: s.stage, label: s.label, state: i < at ? 'done' : i === at ? 'now' : 'next' }));
}

const SOURCES: Record<string, { name: string; costs: string }> = {
  arxiv: { name: 'arXiv', costs: 'some new papers may be missing' },
  huggingface: { name: 'Hugging Face', costs: 'this digest misses its upvotes' },
  openalex: { name: 'OpenAlex', costs: 'some well-cited papers may be missing' },
};

/** What each source that failed means for the digest; `detail` says what went wrong. */
export function sourceNotes(errors: Record<string, string>): { source: string; text: string; detail: string }[] {
  return Object.entries(errors).map(([source, detail]) => {
    const known = SOURCES[source];
    return { source, detail, text: `${known?.name ?? source} could not be read, so ${known?.costs ?? 'some papers may be missing'}.` };
  });
}

/** Why a paper could not be picked (backend app/discovery/domain/eligibility.py, `Out`). */
const REJECTED: Record<string, string> = {
  delivered: 'Shown in an earlier digest',
  on_shelf: 'On your shelf, or on the way there',
  dismissed: 'Dismissed by you',
  blocked_keyword: 'With a keyword you avoid',
  not_published: 'Dated in the future',
  too_old: 'Too old for this digest',
  not_cited: 'Fewer than 10 citations',
  self_published: 'Neither peer reviewed nor on arXiv',
  no_abstract: 'Without an abstract',
  waiting: 'Left for a later digest',
};

const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1).replace(/_/g, ' ');

/** From found to picked, in order. */
export function funnel(counts: RunCounts): { label: string; hint: string; count: number }[] {
  return [
    { label: 'Found', hint: 'by all sources, counted once', count: counts.found },
    { label: 'Not seen before', hint: 'by any earlier digest', count: counts.new },
    { label: 'Could be picked', hint: 'after your rules', count: counts.eligible },
    { label: 'Abstract read', hint: 'and graded', count: counts.triaged },
    { label: 'Picked', hint: 'for the digest', count: counts.picked },
  ];
}

/** Why papers were left out, the most common reason first. */
export function rejections(counts: RunCounts): { reason: string; count: number }[] {
  return Object.entries(counts.rejected)
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1])
    .map(([reason, count]) => ({ reason: REJECTED[reason] ?? sentence(reason), count }));
}

/** "8 papers", "Nothing picked", or how it stands. */
export function runOutcome(run: Pick<RunSummary, 'state' | 'counts'>): string {
  if (run.state === 'failed') return 'Failed';
  if (run.state !== 'done') return 'In progress';
  return run.counts.picked === 0 ? 'Nothing picked' : `${run.counts.picked} ${run.counts.picked === 1 ? 'paper' : 'papers'}`;
}
