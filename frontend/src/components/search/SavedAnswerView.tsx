/** A saved answer (island): what it says and rests on; mark it as wrong, ask again, or forget it. */
import { useState } from 'react';
import { browserApi, type ApiClient } from '../../lib/api/client';
import type { SavedAnswer } from '../../lib/api/types/search';
import { problemOf } from '../../lib/api/problem';
import { ReportBox } from '../discover/ReportBox';
import styles from './Answer.module.css';
import { AnswerBody } from './AnswerBody';
import { forgetAnswer, markAnswer } from './saved';
import { emptySearch, searchHref } from './url-state';

export interface SavedAnswerViewProps {
  initial: SavedAnswer;
  api?: Pick<ApiClient, 'put' | 'delete'>;
}

export function SavedAnswerView({ initial, api = browserApi }: SavedAnswerViewProps) {
  const [answer, setAnswer] = useState(initial);
  const [forgotten, setForgotten] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const forget = async () => {
    setError(null);
    try {
      await forgetAnswer(api, answer.id);
      setForgotten(true);
    } catch (problem) {
      setError(`Could not forget it: ${problemOf(problem).message}`);
    }
  };
  if (forgotten) {
    return (
      <p className={styles.note} role="status">
        Forgotten. <a href="/answers">Your other saved answers</a>
      </p>
    );
  }
  const { problem, note } = answer;
  return (
    <article className={styles.panel} aria-label="Saved answer">
      <AnswerBody answer={answer} />
      <ReportBox
        what="this answer"
        report={problem ? { problem, note } : null}
        onReport={async (mark) => setAnswer(await markAnswer(api, answer.id, mark))}
        onTakeBack={async () => setAnswer(await markAnswer(api, answer.id, null))}
      />
      <div className={styles.actions}>
        <a className={styles.button} href={`${searchHref({ ...emptySearch, q: answer.question })}&ask=1`}>
          Ask again
        </a>
        <button type="button" className={styles.quiet} data-demo-off onClick={() => void forget()}>
          Forget this answer
        </button>
      </div>
      {error ? <p role="alert">{error}</p> : null}
    </article>
  );
}

export default SavedAnswerView;
