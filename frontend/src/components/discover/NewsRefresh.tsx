/** Asks for the news alone, and follows its job; the papers stay as they are. */
import type { DigestNews } from '../../lib/api/types/discover';
import { getRun, refreshNews, type DiscoverApi } from '../../lib/discover/api';
import { problemOf } from '../../lib/api/problem';
import styles from './DigestReader.module.css';
import { JobNote } from './JobNote';
import { useJobRun } from './useJobRun';

export interface NewsRefreshProps {
  runId: string;
  label: string;
  api: DiscoverApi;
  onNews: (news: DigestNews | null) => void;
}

export function NewsRefresh({ runId, label, api, onNews }: NewsRefreshProps) {
  const job = useJobRun<'news'>(async () => {
    try {
      onNews((await getRun(api, runId)).digest?.news ?? null);
    } catch (problem) {
      job.setError(`The news is ready, but could not be shown: ${problemOf(problem).message}. Reload the page.`);
    }
  });
  return (
    <div className={styles.refresh}>
      {job.progress ? (
        <JobNote making="Writing the news" progress={job.progress} />
      ) : (
        <button type="button" className="btn btn-quiet" data-demo-off onClick={() => void job.start('news', () => refreshNews(api, runId))}>
          {label}
        </button>
      )}
      {job.error ? <p role="alert">{job.error}</p> : null}
    </div>
  );
}
