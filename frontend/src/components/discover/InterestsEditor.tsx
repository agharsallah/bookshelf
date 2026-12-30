/**
 * The interests page's state (island): the form with its draft, and the changes suggested
 * from your feedback. Both write the same interests, so they share what is saved.
 */
import { useState } from 'react';
import { browserApi } from '../../lib/api/client';
import type { InterestsPublic } from '../../lib/api/types/discover';
import type { JobPublic } from '../../lib/api/types/jobs';
import { saveInterests, type DiscoverApi } from '../../lib/discover/api';
import { changedFields, serverFieldError, toDraft, validate, type FieldErrors, type InterestsDraft } from '../../lib/discover/interests';
import { problemOf } from '../../lib/api/problem';
import { InterestsForm } from './InterestsForm';
import { Suggestions } from './Suggestions';
import styles from './Interests.module.css';

export interface InterestsEditorProps {
  initial: InterestsPublic;
  /** The job looking for changes, when one is under way. */
  tuning?: JobPublic | null;
  api?: DiscoverApi;
}

export function InterestsEditor({ initial, tuning = null, api = browserApi }: InterestsEditorProps) {
  const [saved, setSaved] = useState(initial.interests);
  const [proposal, setProposal] = useState(initial.proposal);
  const [draft, setDraft] = useState<InterestsDraft>(() => toDraft(initial.interests));
  const [refused, setRefused] = useState<FieldErrors>({});
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const changes = changedFields(saved, draft);
  const dirty = Object.keys(changes).length > 0;

  const show = (now: InterestsPublic, text: string) => {
    setSaved(now.interests);
    setDraft(toDraft(now.interests));
    setProposal(now.proposal);
    setRefused({});
    setMessage({ ok: true, text });
  };
  const change = (part: Partial<InterestsDraft>) => {
    setDraft((d) => ({ ...d, ...part }));
    setRefused({});
    setMessage(null);
  };
  const save = async () => {
    setSaving(true);
    setMessage(null);
    try {
      show(await saveInterests(api, changes), 'Saved. It counts from the next digest.');
    } catch (problem) {
      const { message: why } = problemOf(problem);
      setRefused(serverFieldError(why));
      setMessage({ ok: false, text: `Could not save: ${why}` });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className={styles.editor}>
      <InterestsForm
        draft={draft}
        errors={{ ...refused, ...validate(draft) }}
        dirty={dirty}
        saving={saving}
        message={message}
        onChange={change}
        onSave={() => void save()}
        onReset={() => change(toDraft(saved))}
      />
      <Suggestions proposal={proposal} blocked={dirty || saving} tuning={tuning} api={api} onProposal={setProposal} onAccepted={(now) => show(now, 'The suggested changes are in place.')} />
    </div>
  );
}

export default InterestsEditor;
