/**
 * Discover wire shapes (backend/app/schemas/discovery.py, app/discovery/domain/interests.py;
 * docs/DISCOVERY.md §7): digests, their picks, the best of the last months, your interests.
 */

export const DISCOVERY_TRACKS = ['new', 'proven'] as const;
export type DiscoveryTrack = (typeof DISCOVERY_TRACKS)[number];

export const DISCOVERY_STAGES = ['collect', 'rank', 'write', 'done'] as const;
export type DiscoveryStage = (typeof DISCOVERY_STAGES)[number];

export const FEEDBACK_KINDS = ['save', 'dismiss', 'more_like_this'] as const;
export type FeedbackKind = (typeof FEEDBACK_KINDS)[number];

export const EXPLANATION_KINDS = ['simple', 'visual', 'question'] as const;
export type ExplanationKind = (typeof EXPLANATION_KINDS)[number];

export type RunState = 'queued' | 'running' | 'done' | 'failed';
export type ShelfState = 'none' | 'adding' | 'failed' | 'on_shelf';
export type OverviewPart = 'problem' | 'idea' | 'key_result' | 'limits';

/** A question that makes you recall the point, and what a good answer says. */
export interface SelfCheck {
  question: string;
  answer: string;
}

export interface PaperOverview {
  problem: string;
  idea: string;
  key_result: string;
  limits: string;
  for_whom: string;
  /** Verbatim from the paper, checked. */
  quotes: { text: string; supports: OverviewPart }[];
  /** What the overview was written from. */
  basis: 'full_text' | 'abstract';
  /** The one sentence to keep. Null, like `check`, on overviews written before there was one. */
  takeaway: string | null;
  terms: { term: string; meaning: string }[];
  check: SelfCheck | null;
}

export const PAPER_RELATIONS = ['contradicts', 'supports', 'extends', 'repeats'] as const;
export type PaperRelationKind = (typeof PAPER_RELATIONS)[number];

/** Something you knew before: a place in the reader (`slug`, `anchor`) or a digest's paper. */
export interface KnownItem {
  kind: 'claim' | 'chapter' | 'digest' | 'note';
  title: string;
  text: string;
  slug: string | null;
  anchor: string | null;
  paper_id: string | null;
}

/** What a paper changes about what you know and work on. */
export interface PaperConnections {
  relations: { relation: PaperRelationKind; text: string; known: KnownItem }[];
  try_this: { goal: string; text: string } | null;
}

export const REPORT_PROBLEMS = ['wrong', 'unclear', 'missing'] as const;
export type ReportProblem = (typeof REPORT_PROBLEMS)[number];

/** A text you marked as wrong, until it is written again. */
export interface ReportRef {
  /** `overview`, `connections` or an explanation's id. */
  source_key: string;
  problem: ReportProblem;
  note: string;
}

/** An explanation that exists; its body is loaded when it is opened. */
export interface ExplanationRef {
  id: string;
  kind: ExplanationKind;
  question: string | null;
}

export interface PaperGrades {
  novelty: number;
  evidence: number;
  usefulness: number;
  clarity: number;
  note: string;
}

export interface PaperSignals {
  upvotes: number | null;
  stars: number | null;
  citations: number | null;
  /** 0–1 among works of the same field and age. */
  citation_percentile: number | null;
  citations_per_month: number | null;
}

export interface PaperShelfState {
  state: ShelfState;
  /** Once ingested. */
  document_slug: string | null;
  /** While adding, or the failed one. */
  job_id: string | null;
}

export interface DiscoveryPaper {
  id: string;
  title: string;
  authors: string[];
  abstract: string | null;
  categories: string[];
  topics: string[];
  sources: string[];
  /** `YYYY-MM-DD`. */
  published_on: string;
  venue: string | null;
  peer_reviewed: boolean;
  is_survey: boolean;
  arxiv_id: string | null;
  doi: string | null;
  url: string | null;
  pdf_url: string | null;
  code_url: string | null;
  project_url: string | null;
  signals: PaperSignals;
  grades: PaperGrades | null;
  overview: PaperOverview | null;
  /** null: not looked for yet. */
  connections: PaperConnections | null;
  reports: ReportRef[];
  feedback: FeedbackKind[];
  shelf: PaperShelfState;
  explanations: ExplanationRef[];
  /** `overview` and the ids of explanations that have a review card. */
  remembered: string[];
  /** The digest that showed it. */
  delivered_on: string | null;
  delivered_run_id: string | null;
}

export interface Pick {
  position: number;
  track: DiscoveryTrack;
  /** A strong paper outside the topics. */
  wildcard: boolean;
  score: number;
  score_parts: Record<string, number>;
  why: string[];
  paper: DiscoveryPaper;
}

export interface ShortlistItem {
  paper_id: string;
  title: string;
  url: string | null;
  track: DiscoveryTrack;
  score: number;
  /** Why it was not picked. */
  reason: string;
}

export interface RunCounts {
  found: number;
  new: number;
  eligible: number;
  triaged: number;
  picked: number;
  rejected: Record<string, number>;
}

/** A headline and where it leads. */
export interface NewsLink {
  /** The feed it came from. */
  source: string;
  /** The website it leads to. */
  site: string;
  title: string;
  url: string;
  summary: string;
  /** On Hacker News. */
  discussion_url: string | null;
  points: number | null;
  comments: number | null;
}

/** An event of the day. */
export interface NewsStory {
  headline: string;
  text: string;
  /** What it means for a goal or topic of yours. */
  why?: string | null;
  sources: string[];
  links: NewsLink[];
}

export interface NewsEntry {
  text: string;
  link: NewsLink;
}

export interface DigestNews {
  /** What several sources tell, then the best of the rest. */
  stories: NewsStory[];
  talked_about: NewsEntry[];
  worth_reading: NewsEntry | null;
  /** The headlines that matter to you. */
  sections: { name: string; links: NewsLink[] }[];
  /** Sources that did not answer. */
  missing: string[];
  read_at: string;
}

export interface DigestBody {
  headline: string;
  intro: string;
  /** The one idea to know before reading; null when none is needed. */
  primer: { concept: string; text: string } | null;
  themes: { title: string; text: string; paper_ids: string[] }[];
  /** null when there was none, and on digests written before there was any. */
  news: DigestNews | null;
}

export interface RunSummary {
  id: string;
  run_date: string;
  /** 0: the day's digest; 1, 2…: "Find more". */
  sequence: number;
  trigger: 'schedule' | 'manual';
  state: RunState;
  stage: DiscoveryStage;
  error: string | null;
  job_id: string | null;
  headline: string | null;
  paper_titles: string[];
  counts: RunCounts;
  created_at: string;
  finished_at: string | null;
}

/** The step a run is at (backend app/discovery/application/activity.py). */
export type ActivityKey =
  | 'arxiv'
  | 'huggingface'
  | 'openalex'
  | 'storing'
  | 'filtering'
  | 'comparing'
  | 'grading'
  | 'choosing'
  | 'reading'
  | 'connecting'
  | 'digest'
  | 'news';

export interface RunActivity {
  step: {
    key: ActivityKey;
    done: number;
    /** null: it cannot be counted. */
    total: number | null;
    /** Already done when the step started. */
    base: number;
    detail: string | null;
    started_at: string;
  } | null;
  /** `found` null: nothing had to be asked again. */
  searches: { source: string; query: string; found: number | null; ok: boolean }[];
  /** The newest abstracts graded, newest first; `grade` 1–5. */
  graded: { title: string; grade: number; note: string }[];
  reading: { title: string; state: 'waiting' | 'reading' | 'done' | 'failed' }[];
  updated_at: string;
}

export interface RunProgress extends RunSummary {
  /** null until its first job starts. */
  activity: RunActivity | null;
}

export interface RunDetail extends RunProgress {
  digest: DigestBody | null;
  picks: Pick[];
  shortlist: ShortlistItem[];
  source_errors: Record<string, string>;
  interests: Interests;
}

export const QUESTION_KINDS = ['recall', 'guess'] as const;
export type QuestionKind = (typeof QUESTION_KINDS)[number];

export const ANSWER_VERDICTS = ['knew', 'partly', 'missed'] as const;
export type AnswerVerdict = (typeof ANSWER_VERDICTS)[number];

/** What you answered, and once it is graded, how it compares. */
export interface GivenAnswer {
  id: string;
  state: 'grading' | 'graded' | 'failed' | 'skipped';
  error: string | null;
  answer: string | null;
  verdict: AnswerVerdict | null;
  feedback: string | null;
  /** What was missing; the next digests look for papers that explain it. */
  gap: { concept: string; text: string } | null;
  /** null while it is being graded. */
  expected: string | null;
  /** When the question comes back. */
  due: string | null;
}

/** One question a day: about an earlier paper, or a guess before you read today's first. */
export interface DigestQuestion {
  kind: QuestionKind;
  paper_id: string;
  paper_title: string;
  source_key: string;
  question: string;
  answer: GivenAnswer | null;
}

/** `live`: a newer run without papers to show: in progress, failed, or done with no picks. */
export interface DiscoverToday {
  run: RunDetail | null;
  live: RunProgress | null;
  /** null when the daily run is off. */
  next_run_at: string | null;
  /** Papers' cards waiting for a review. */
  cards_due: number;
  question: DigestQuestion | null;
}

export interface ProvenPaper {
  rank: number;
  score: number;
  score_parts: Record<string, number>;
  paper: DiscoveryPaper;
}

export const PROVEN_MONTHS = [1, 3, 6, 12, 24] as const;
export type ProvenMonths = (typeof PROVEN_MONTHS)[number];

export interface Topic {
  name: string;
  description: string;
}

/** Something you are working on: a project, a decision, a question. */
export interface Goal {
  title: string;
  detail: string;
}

export interface Interests {
  /** The daily run; a run by hand always works. */
  enabled: boolean;
  /** `HH:MM`, the server's local time. */
  run_at: string;
  topics: Topic[];
  goals: Goal[];
  categories: string[];
  boost_keywords: string[];
  block_keywords: string[];
  authors: string[];
  new_per_run: number;
  proven_per_run: number;
  proven_months: number;
  wildcard: boolean;
}

export interface InterestsProposal {
  interests: Interests;
  changes: { change: string; because: string }[];
  created_at: string;
}

export interface InterestsPublic {
  interests: Interests;
  proposal: InterestsProposal | null;
  updated_at: string | null;
}
