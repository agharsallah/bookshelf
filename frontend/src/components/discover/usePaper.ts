/**
 * One paper's texts as they are now: what you marked as wrong, and what is being written again.
 */
import { useState } from 'react';
import type { DiscoveryPaper, ReportRef } from '../../lib/api/types/discover';
import type { DiscoverApi } from '../../lib/discover/api';
import { getPaper, refreshPart, sendReport, takeReportBack } from '../../lib/discover/learn';
import { problemOf } from '../../lib/api/problem';
import { useJobRun } from './useJobRun';

export type PaperPart = 'overview' | 'connections';

export function usePaper(initial: DiscoveryPaper, api: DiscoverApi) {
  const [paper, setPaper] = useState(initial);

  const reload = async () => {
    try {
      setPaper(await getPaper(api, initial.id));
    } catch (problem) {
      run.setError(`It is ready, but could not be shown: ${problemOf(problem).message}. Reload the page.`);
    }
  };
  const run = useJobRun<PaperPart>(reload);

  /** Throws what went wrong, for the form that asked. */
  const change = async (request: Promise<DiscoveryPaper>) => setPaper(await request);

  return {
    paper,
    reload,
    reportOf: (key: string) => paper.reports.find((r) => r.source_key === key) ?? null,
    report: (report: ReportRef) => change(sendReport(api, paper.id, report)),
    takeBack: (key: string) => change(takeReportBack(api, paper.id, key)),
    writeAgain: (part: PaperPart) => void run.start(part, () => refreshPart(api, paper.id, part)),
    pending: run.pending,
    progress: run.progress,
    error: run.error,
  };
}

export type PaperTexts = ReturnType<typeof usePaper>;
