/**
 * "These sections are right": accepts a paper's guessed outline unedited
 * (`POST /documents/{ref}/outline/confirm`), which starts its pipeline, then reloads the
 * page so it shows what is under way.
 */
import { useState } from 'react';
import { browserApi, type ApiClient } from '../../lib/api/client';
import type { OutlineConfirmed } from '../../lib/api/types/documents';
import { problemOf, type ProblemInfo } from '../../lib/api/problem';
import { Problem } from '../common/Problem';

export interface ConfirmOutlineProps {
  slug: string;
  api?: Pick<ApiClient, 'post'>;
  onConfirmed?: () => void;
}

export function ConfirmOutline({ slug, api = browserApi, onConfirmed = () => location.reload() }: ConfirmOutlineProps) {
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<ProblemInfo | null>(null);

  const confirm = async () => {
    setSending(true);
    setProblem(null);
    try {
      await api.post<OutlineConfirmed>(`documents/${encodeURIComponent(slug)}/outline/confirm`);
      onConfirmed();
    } catch (error) {
      setProblem(problemOf(error));
      setSending(false);
    }
  };

  return (
    <div data-demo-off>
      <button type="button" className="btn btn-primary" disabled={sending} onClick={() => void confirm()}>
        {sending ? 'Confirming…' : 'These sections are right'}
      </button>
      {problem ? <Problem inline title="The sections were not confirmed." problem={problem} /> : null}
    </div>
  );
}

export default ConfirmOutline;
