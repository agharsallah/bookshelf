/** `GET /quality` (backend/app/schemas/quality.py; docs/QUALITY.md). */
import type { ReportProblem } from './discover';

/** What one version of a skill wrote, and how much of it you marked. */
export interface WriterQuality {
  /** `<skill>@<version>`. */
  version: string;
  written: number;
  reported: number;
}

export interface ReportedText {
  paper_id: string;
  paper_title: string;
  source_key: string;
  problem: ReportProblem;
  note: string;
  version: string;
  created_at: string;
  /** Written again since. */
  resolved_at: string | null;
}

/** One run of the test questions (`python -m app.evals`); each number but the counts is 0–1. */
export interface EvalRun {
  at: string;
  answers: boolean;
  note: string;
  summary: Record<string, number>;
  failed: string[];
}

export interface Quality {
  writers: WriterQuality[];
  reports: ReportedText[];
  answers_saved: number;
  answers_marked: number;
  runs: EvalRun[];
}
