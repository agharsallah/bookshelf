/** A list you add to and take from, each entry a short name and what you mean by it. */
import { useId, useRef } from 'react';
import type { FieldErrors } from '../../lib/discover/interests';
import styles from './Interests.module.css';

export interface EntriesFieldProps<K extends string, T extends string> {
  /** Where the entries sit in the interests: errors are at `<path>.<index>.<key>`. */
  path: string;
  legend: string;
  hint: string;
  /** What one entry is called: "topic". */
  noun: string;
  name: { key: K; label: string; placeholder?: string };
  text: { key: T; label: string; placeholder?: string };
  entries: readonly Record<K | T, string>[];
  max: number;
  errors: FieldErrors;
  disabled?: boolean;
  onChange: (entries: Record<K | T, string>[]) => void;
}

export function EntriesField<K extends string, T extends string>({ path, legend, hint, noun, name, text, entries, max, errors, disabled = false, onChange }: EntriesFieldProps<K, T>) {
  const id = useId();
  const addButton = useRef<HTMLButtonElement>(null);
  const change = (at: number, key: K | T, value: string) => onChange(entries.map((e, i) => (i === at ? { ...e, [key]: value } : e)));
  const add = () => onChange([...entries, { [name.key]: '', [text.key]: '' } as Record<K | T, string>]);
  const remove = (at: number) => {
    onChange(entries.filter((_, i) => i !== at));
    addButton.current?.focus();
  };

  return (
    <fieldset className={styles.fieldset} disabled={disabled}>
      <legend className={styles.legend}>{legend}</legend>
      <p className={styles.hint}>{hint}</p>
      {entries.length > 0 ? (
        <ol className={styles.topics}>
          {entries.map((entry, i) => {
            const nameError = errors[`${path}.${i}.${name.key}`];
            const textError = errors[`${path}.${i}.${text.key}`];
            return (
              <li key={i}>
                <div className={styles.field}>
                  <label className={styles.label} htmlFor={`${id}-name-${i}`}>
                    {name.label}
                  </label>
                  <input
                    id={`${id}-name-${i}`}
                    className={styles.input}
                    value={entry[name.key]}
                    placeholder={name.placeholder}
                    autoComplete="off"
                    aria-invalid={nameError ? true : undefined}
                    aria-describedby={nameError ? `${id}-name-${i}-error` : undefined}
                    onChange={(e) => change(i, name.key, e.target.value)}
                  />
                  {nameError ? (
                    <p id={`${id}-name-${i}-error`} className={styles.error}>
                      {nameError}
                    </p>
                  ) : null}
                </div>
                <div className={styles.field}>
                  <label className={styles.label} htmlFor={`${id}-text-${i}`}>
                    {text.label}
                  </label>
                  <textarea
                    id={`${id}-text-${i}`}
                    className={styles.input}
                    rows={2}
                    value={entry[text.key]}
                    placeholder={text.placeholder}
                    aria-invalid={textError ? true : undefined}
                    aria-describedby={textError ? `${id}-text-${i}-error` : undefined}
                    onChange={(e) => change(i, text.key, e.target.value)}
                  />
                  {textError ? (
                    <p id={`${id}-text-${i}-error`} className={styles.error}>
                      {textError}
                    </p>
                  ) : null}
                </div>
                <button type="button" className="btn btn-quiet" aria-label={`Remove ${noun} ${entry[name.key] || i + 1}`} onClick={() => remove(i)}>
                  Remove
                </button>
              </li>
            );
          })}
        </ol>
      ) : null}
      {errors[path] ? (
        <p className={styles.error} role="alert">
          {errors[path]}
        </p>
      ) : null}
      <div>
        <button ref={addButton} type="button" className="btn" disabled={entries.length >= max} onClick={add}>
          Add a {noun}
        </button>
      </div>
    </fieldset>
  );
}
