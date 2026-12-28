/** How something being made is doing; when only you can get it going, it says so and where. */
import type { JobProgress } from '../../lib/jobs/progress';

export interface JobNoteProps {
  /** "Writing an explanation". */
  making: string;
  progress: Pick<JobProgress, 'phase' | 'text'>;
}

export function JobNote({ making, progress }: JobNoteProps) {
  if (progress.phase === 'paused' || progress.phase === 'stalled') {
    return (
      <>
        {making} has to wait: {progress.phase === 'paused' ? 'your queue is paused' : 'the app that runs your AI skills is not open'}. <a href="/pipeline">Open the pipeline</a> to {progress.phase === 'paused' ? 'resume it' : 'see why'}.
      </>
    );
  }
  return (
    <>
      {making}, usually a minute or two. {progress.text}
    </>
  );
}
