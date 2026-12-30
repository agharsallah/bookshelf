/**
 * One question a day, at the top of the digest (island; docs/DISCOVERY.md §12): about a paper of
 * an earlier digest, or a guess before you read today's first. Your answer is compared with the
 * paper's; what was missing can be explained at once, and steers the next digests.
 */
import { useEffect, useEffectEvent, useState, type FormEvent, type KeyboardEvent } from 'react';
import { browserApi } from '../../lib/api/client';
import type { AnswerVerdict, DigestQuestion, GivenAnswer, QuestionKind } from '../../lib/api/types/discover';
import type { DiscoverApi } from '../../lib/discover/api';
import { longDay } from '../../lib/discover/format';
import { giveAnswer, gradeAnswerAgain, paperHref, readAnswer } from '../../lib/discover/learn';
import { shortError } from '../../lib/discover/run';
import { useJobStream } from '../../lib/hooks/useJobStream';
import { Blocks } from '../blocks/Blocks';
import { problemOf } from '../../lib/api/problem';
import styles from './DailyQuestion.module.css';
import { JobNote } from './JobNote';
import { useExplanations } from './useExplanations';

const INTRO: Record<QuestionKind, string> = {
  recall: 'From an earlier digest. What do you remember?',
  guess: 'Before you read today’s papers. What would you guess?',
};
const VERDICTS: Record<QuestionKind, Record<AnswerVerdict, string>> = {
  recall: { knew: 'You remember it.', partly: 'You have part of it.', missed: 'This one slipped away.' },
  guess: { knew: 'Good guess: that is what they found.', partly: 'Close: part of it is right.', missed: 'The paper found something else.' },
};
/** Longer and longer between looks: a grade takes seconds, a busy queue minutes. */
const wait = (tries: number) => Math.min(15_000, 1500 * 1.4 ** tries);

export interface DailyQuestionProps {
  question: DigestQuestion;
  api?: DiscoverApi;
}

/** The answer, asked for again until it is graded. */
function useGiven(initial: GivenAnswer | null, api: Pick<DiscoverApi, 'get'>) {
  const [given, setGiven] = useState(initial);
  const [tries, setTries] = useState(0);
  const waiting = given?.state === 'grading' ? given.id : null;
  const look = useEffectEvent(async (id: string) => {
    try {
      setGiven(await readAnswer(api, id));
    } catch {
      // The next look may find it.
    }
    setTries((n) => n + 1);
  });
  useEffect(() => {
    if (!waiting) return;
    const timer = setTimeout(() => void look(waiting), wait(tries));
    return () => clearTimeout(timer);
  }, [waiting, tries]);
  return { given, set: (now: GivenAnswer) => { setTries(0); setGiven(now); } };
}

function Graded({ question, given, api }: { question: DigestQuestion; given: GivenAnswer; api: DiscoverApi }) {
  const made = useExplanations({ id: question.paper_id, explanations: [] }, api);
  const { verdict, gap } = given;
  if (!verdict) return null;
  return (
    <>
      <p className={styles.verdict} data-verdict={verdict}>
        {VERDICTS[question.kind][verdict]}
      </p>
      {given.feedback ? <p className={styles.text}>{given.feedback}</p> : null}
      <dl className={styles.compare}>
        <div>
          <dt>You said</dt>
          <dd>{given.answer}</dd>
        </div>
        <div>
          <dt>The paper says</dt>
          <dd>{given.expected}</dd>
        </div>
        {gap ? (
          <div>
            <dt>Worth learning</dt>
            <dd>
              <strong>{gap.concept}.</strong> {gap.text}
            </dd>
          </div>
        ) : null}
      </dl>
      {made.shown ? (
        <div className={styles.explanation} role="region" aria-label="Explanation">
          <h3>{made.shown.title}</h3>
          <Blocks blocks={made.shown.blocks} />
        </div>
      ) : null}
      <div className={styles.actions}>
        {gap && !made.shown ? (
          <button type="button" className="btn btn-primary" data-demo-off aria-disabled={made.pending !== null || undefined} onClick={() => void made.ask('question', `What is ${gap.concept}, and what does it explain here?`)}>
            Explain it to me
          </button>
        ) : null}
        <a className="btn" href={paperHref(question.paper_id)}>
          Open this paper
        </a>
      </div>
      <p className={styles.note} role="status">
        {made.progress ? <JobNote making="Looking for the answer" progress={made.progress} /> : null}
        {made.error ? <span className={styles.error}>{made.error}</span> : null}
      </p>
      <p className={styles.note}>
        {given.due ? `This question comes back on ${longDay(given.due)}.` : null}
        {gap ? ` The next digests will look for papers that explain ${gap.concept}.` : null}
      </p>
    </>
  );
}

export function DailyQuestion({ question, api = browserApi }: DailyQuestionProps) {
  const { given, set } = useGiven(question.answer, api);
  const { queue } = useJobStream({ enabled: given?.state === 'grading' });
  const held = queue?.paused ? 'paused' : queue?.unclaimed_kinds.includes('grade_answer') ? 'stalled' : null;
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ready = draft.trim().length > 0;

  const send = async (request: () => Promise<GivenAnswer>) => {
    if (sending) return;
    setSending(true);
    setError(null);
    try {
      set(await request());
    } catch (problem) {
      setError(`Could not send it: ${problemOf(problem).message}`);
    } finally {
      setSending(false);
    }
  };
  const answer = (event?: FormEvent) => {
    event?.preventDefault();
    if (ready) void send(() => giveAnswer(api, question, draft.trim()));
  };
  const onKey = (event: KeyboardEvent) => {
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) answer();
  };

  if (given?.state === 'skipped') return null;
  // Answered on an earlier visit today: out of the way of the digest, one click from it.
  if (question.answer?.verdict && given?.verdict) {
    return (
      <details className={styles.answered}>
        <summary>Today’s question, answered. {VERDICTS[question.kind][given.verdict]}</summary>
        <section className={styles.question} aria-labelledby="daily-question">
          <h2 id="daily-question">{question.question}</h2>
          <Graded question={question} given={given} api={api} />
        </section>
      </details>
    );
  }
  return (
    <section className={styles.question} aria-labelledby="daily-question">
      <p className={styles.intro}>{INTRO[question.kind]}</p>
      <h2 id="daily-question">{question.question}</h2>
      <p className={styles.note}>
        About <cite>{question.paper_title}</cite>
      </p>
      {given === null ? (
        <form onSubmit={answer}>
          <label className="visually-hidden" htmlFor="daily-answer">
            Your answer
          </label>
          <textarea id="daily-answer" rows={2} maxLength={4000} value={draft} placeholder="A sentence or two, from memory" data-demo-off onChange={(event) => setDraft(event.target.value)} onKeyDown={onKey} />
          <div className={styles.actions}>
            <button type="submit" className="btn btn-primary" data-demo-off aria-disabled={!ready || sending || undefined}>
              {sending ? 'Sending…' : 'Check my answer'}
            </button>
            <button type="button" className="btn btn-quiet" data-demo-off aria-disabled={sending || undefined} onClick={() => void send(() => giveAnswer(api, question))}>
              Not today
            </button>
          </div>
        </form>
      ) : given.state === 'graded' ? (
        <Graded question={question} given={given} api={api} />
      ) : given.state === 'failed' ? (
        <div className={styles.actions}>
          <p className={styles.error}>Your answer is kept, but it could not be checked{given.error ? `: ${shortError(given.error)}` : '.'}</p>
          <button type="button" className="btn" data-demo-off aria-disabled={sending || undefined} onClick={() => void send(() => gradeAnswerAgain(api, given.id))}>
            Check it again
          </button>
        </div>
      ) : (
        <p className={styles.note} role="status">
          {held ? <JobNote making="Checking your answer" progress={{ phase: held, text: '' }} /> : 'Comparing your answer with the paper. You can read on meanwhile.'}
        </p>
      )}
      {error ? (
        <p className={styles.error} role="alert">
          {error}
        </p>
      ) : null}
    </section>
  );
}

export default DailyQuestion;
