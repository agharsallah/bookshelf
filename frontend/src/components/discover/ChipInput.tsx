/**
 * A list of words as removable chips, with a field to add more: Enter, "Add" or leaving
 * the field adds what you typed, so nothing typed is lost when you save.
 */
import { useId, useRef, useState, type KeyboardEvent } from 'react';
import { chipProblem, type ChipField } from '../../lib/discover/interests';
import styles from './Interests.module.css';

export interface ChipInputProps {
  field: ChipField;
  label: string;
  hint: string;
  placeholder: string;
  values: readonly string[];
  /** A problem with the list as a whole. */
  error?: string | undefined;
  disabled?: boolean;
  onChange: (values: string[]) => void;
}

export function ChipInput({ field, label, hint, placeholder, values, error, disabled = false, onChange }: ChipInputProps) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const shown = problem ?? error;

  const add = () => {
    const word = text.trim();
    if (!word) return;
    const refused = chipProblem(field, word, values);
    setProblem(refused);
    if (refused) return;
    onChange([...values, word]);
    setText('');
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key !== 'Enter' || event.nativeEvent.isComposing) return;
    event.preventDefault(); // not the form's Save
    add();
  };
  const remove = (value: string) => {
    onChange(values.filter((v) => v !== value));
    setProblem(null);
    input.current?.focus();
  };

  return (
    <div className={styles.field}>
      <label className={styles.label} htmlFor={id}>
        {label}
      </label>
      <p id={`${id}-hint`} className={styles.hint}>
        {hint}
      </p>
      {values.length > 0 ? (
        <ul className={styles.chips} aria-label={label}>
          {values.map((value) => (
            <li key={value}>
              <span>{value}</span>
              <button type="button" disabled={disabled} aria-label={`Remove ${value}`} onClick={() => remove(value)}>
                <span aria-hidden="true">×</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <div className={styles.addRow}>
        <input
          ref={input}
          id={id}
          className={styles.input}
          value={text}
          placeholder={placeholder}
          disabled={disabled}
          autoComplete="off"
          aria-invalid={shown ? true : undefined}
          aria-describedby={shown ? `${id}-hint ${id}-error` : `${id}-hint`}
          onChange={(e) => {
            setText(e.target.value);
            setProblem(null);
          }}
          onKeyDown={onKeyDown}
          onBlur={add}
        />
        <button type="button" className="btn" disabled={disabled || !text.trim()} onClick={add}>
          Add
        </button>
      </div>
      {shown ? (
        <p id={`${id}-error`} className={styles.error} role="alert">
          {shown}
        </p>
      ) : null}
    </div>
  );
}
