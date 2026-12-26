/**
 * Every setting of the digest. Each field is checked as you change it; saving sends only
 * what changed, and what you typed stays if the API refuses it.
 */
import type { SubmitEvent } from 'react';
import { PROVEN_MONTHS } from '../../lib/api/types/discover';
import { periodName } from '../../lib/discover/filters';
import { LIMITS, type ChipField, type FieldErrors, type InterestsDraft } from '../../lib/discover/interests';
import { Field } from '../builds/Field';
import { Check } from '../settings/Controls';
import { ChipInput } from './ChipInput';
import { EntriesField } from './EntriesField';
import styles from './Interests.module.css';

const CHIPS: readonly { field: ChipField; label: string; hint: string; placeholder: string }[] = [
  { field: 'boost_keywords', label: 'Keywords to prefer', hint: 'Papers that mention these rank higher.', placeholder: 'e.g. tool use' },
  { field: 'block_keywords', label: 'Keywords to avoid', hint: 'Papers that mention these are never picked.', placeholder: 'e.g. medical imaging' },
  { field: 'authors', label: 'Authors to follow', hint: 'New papers by these people rank higher.', placeholder: 'e.g. Percy Liang' },
  { field: 'categories', label: 'arXiv categories', hint: 'Where new papers are looked for.', placeholder: 'e.g. cs.AI' },
];

export interface InterestsFormProps {
  draft: InterestsDraft;
  errors: FieldErrors;
  dirty: boolean;
  saving: boolean;
  /** What became of the last save. */
  message: { ok: boolean; text: string } | null;
  onChange: (part: Partial<InterestsDraft>) => void;
  onSave: () => void;
  onReset: () => void;
}

export function InterestsForm({ draft, errors, dirty, saving, message, onChange, onSave, onReset }: InterestsFormProps) {
  const invalid = Object.keys(errors).length > 0;
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (dirty && !invalid && !saving) onSave();
  };

  return (
    <form className={styles.form} aria-label="Your interests" noValidate onSubmit={submit}>
      <EntriesField
        path="goals"
        legend="What you are working on"
        hint="A project, a decision, a question. Papers that may help with it come first, and each one says what to try."
        noun="goal"
        name={{ key: 'title', label: 'Goal', placeholder: 'e.g. Ship a code review agent' }}
        text={{ key: 'detail', label: 'What would help', placeholder: 'e.g. It misses bugs in large changes; I need better ways to pick context' }}
        entries={draft.goals}
        max={LIMITS.goals}
        errors={errors}
        disabled={saving}
        onChange={(goals) => onChange({ goals })}
      />
      <EntriesField
        path="topics"
        legend="Topics"
        hint="What you want to read about. The description helps to find papers that use other words for it."
        noun="topic"
        name={{ key: 'name', label: 'Name' }}
        text={{ key: 'description', label: 'In plain words' }}
        entries={draft.topics}
        max={LIMITS.topics}
        errors={errors}
        disabled={saving}
        onChange={(topics) => onChange({ topics })}
      />

      <div className={styles.section}>
        {CHIPS.map((c) => (
          <ChipInput key={c.field} {...c} values={draft[c.field]} error={errors[c.field]} disabled={saving} onChange={(values) => onChange({ [c.field]: values })} />
        ))}
      </div>

      <fieldset className={styles.fieldset} disabled={saving}>
        <legend className={styles.legend}>The digest</legend>
        <Check label="Make a digest every day" hint="When off, you can still ask for one on the Discover page." checked={draft.enabled} onChange={(enabled) => onChange({ enabled })} />
        <div className={styles.columns}>
          <Field label="Time" hint="When it is made, if the computer is on" error={errors.run_at}>
            <input className={styles.input} type="time" value={draft.run_at} onChange={(e) => onChange({ run_at: e.target.value })} />
          </Field>
          <Field label="New papers" hint="Just published" error={errors.new_per_run}>
            <input className={styles.input} type="number" inputMode="numeric" min={0} max={LIMITS.perRun} value={draft.new_per_run} onChange={(e) => onChange({ new_per_run: e.target.value })} />
          </Field>
          <Field label="Proven papers" hint="Already well cited" error={errors.proven_per_run}>
            <input className={styles.input} type="number" inputMode="numeric" min={0} max={LIMITS.perRun} value={draft.proven_per_run} onChange={(e) => onChange({ proven_per_run: e.target.value })} />
          </Field>
          <Field label="Proven papers from" hint="How far back to look" error={errors.proven_months}>
            <select className={styles.input} value={draft.proven_months} onChange={(e) => onChange({ proven_months: Number(e.target.value) })}>
              {PROVEN_MONTHS.map((m) => (
                <option key={m} value={m}>
                  The last {periodName(m)}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <Check label="Include one paper outside your topics" hint="Only when a strong one came out." checked={draft.wildcard} onChange={(wildcard) => onChange({ wildcard })} />
      </fieldset>

      <div className={styles.save}>
        <button type="submit" className="btn btn-primary" data-demo-off disabled={!dirty || invalid || saving} aria-busy={saving || undefined}>
          {saving ? 'Saving…' : 'Save changes'}
        </button>
        {dirty ? (
          <button type="button" className="btn btn-quiet" disabled={saving} onClick={onReset}>
            Undo changes
          </button>
        ) : null}
        <p className={message && !message.ok ? styles.error : styles.hint} role="status">
          {invalid ? 'Fix the marked fields to save.' : (message?.text ?? (dirty ? 'You have changes that are not saved.' : ''))}
        </p>
      </div>
    </form>
  );
}
