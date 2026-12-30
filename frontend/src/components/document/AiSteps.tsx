/**
 * A document added as it is: nothing was made with AI, and this is where that starts
 * (`POST /documents/{ref}/ai`). One step can run alone (explanations, or chapter summaries)
 * and leaves the rest waiting; "Run every step" hands the document to the pipeline.
 */
import { useState } from 'react';
import { browserApi, type ApiClient } from '../../lib/api/client';
import type { AiStep } from '../../lib/api/types/documents';
import { startAiSteps } from '../../lib/jobs/api';
import { problemOf, type ProblemInfo } from '../../lib/api/problem';
import { Problem } from '../common/Problem';
import styles from './AiSteps.module.css';

export interface AiStepsProps {
  slug: string;
  /** Papers have no chapter summaries. */
  paper?: boolean;
  /** False while it is being parsed or its outline waits for you: single steps need the chapters. */
  parsed?: boolean;
  api?: Pick<ApiClient, 'post'>;
}

const STEPS: readonly { step: AiStep; label: string }[] = [
  { step: 'everything', label: 'Run every step' },
  { step: 'explanations', label: 'Explain figures, code and tables' },
  { step: 'summaries', label: 'Summarize the chapters' },
];

export function AiSteps({ slug, paper = false, parsed = true, api = browserApi }: AiStepsProps) {
  const [busy, setBusy] = useState<AiStep | null>(null);
  const [problem, setProblem] = useState<ProblemInfo | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const [started, setStarted] = useState(false);

  const run = async (step: AiStep) => {
    setBusy(step);
    setProblem(null);
    try {
      const { document, jobs } = await startAiSteps(api, slug, step);
      setStarted(!document.as_is);
      setSaid(message(step, jobs.length));
    } catch (error) {
      setProblem(problemOf(error));
    } finally {
      setBusy(null);
    }
  };

  const steps = STEPS.filter(({ step }) => step === 'everything' || (parsed && !(paper && step === 'summaries')));
  return (
    <section className={styles.panel} aria-labelledby="ai-steps-title">
      <h2 id="ai-steps-title" className={styles.title}>
        {started ? 'The AI steps have started' : 'Added as it is, without AI'}
      </h2>
      {started ? null : (
        <>
          <p>You can read it now, and search it once it is indexed. Explanations, summaries and study notes are made only when you ask.</p>
          <p className={styles.actions} data-demo-off>
            {steps.map(({ step, label }) => (
              <button key={step} type="button" disabled={busy !== null} data-main={step === 'everything' ? '' : undefined} onClick={() => void run(step)}>
                {busy === step ? 'Starting…' : label}
              </button>
            ))}
          </p>
        </>
      )}
      <p role="status">{said}</p>
      {problem ? <Problem inline title="It was not started." problem={problem} /> : null}
    </section>
  );
}

function message(step: AiStep, jobs: number): string {
  if (jobs > 0) return `${jobs === 1 ? '1 job is' : `${jobs} jobs are`} queued. AI jobs run while the app is open on your computer.`;
  return step === 'everything' ? 'It starts as soon as the document is parsed and its outline is confirmed.' : 'Nothing to do: it is already queued, or there is none in this document.';
}

export default AiSteps;
