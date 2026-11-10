/**
 * The confirmation before a sync: both databases side by side, how to sync (add what is
 * missing, the default, or replace everything), a warning when replacing would throw newer
 * work away, and a backup of the destination (on by default).
 */
import { useEffect, useId, useRef, useState } from 'react';
import type { DatabaseStatus, DatabaseTarget, DatabaseTargetPublic, SyncMode } from '../../lib/api/types/database';
import { countsLine, lastChangeLine, other, overwriteWarning, syncVerb, targetOf } from './database';
import styles from './Database.module.css';

export interface SyncDialogProps {
  status: DatabaseStatus;
  /** The database copied from; null keeps the dialog closed. */
  source: DatabaseTarget | null;
  busy: boolean;
  onConfirm: (backup: boolean, mode: SyncMode) => void;
  onClose: () => void;
}

function Side({ role, target }: { role: string; target: DatabaseTargetPublic | undefined }) {
  return (
    <div className={styles.side}>
      <span className={styles.role}>{role}</span>
      <strong>{target?.label}</strong>
      {target?.counts ? (
        <>
          <span>{countsLine(target.counts)}</span>
          <span className={styles.muted}>{lastChangeLine(target.counts)}</span>
        </>
      ) : null}
    </div>
  );
}

export function SyncDialog({ status, source, busy, onConfirm, onClose }: SyncDialogProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [backup, setBackup] = useState(status.can_back_up);
  const [replace, setReplace] = useState(false);
  const id = useId();
  const open = source !== null;

  useEffect(() => {
    const el = dialog.current;
    if (!el) return;
    if (open && !el.open) el.showModal?.();
    if (!open && el.open) el.close?.();
    if (open) {
      setBackup(status.can_back_up);
      setReplace(false);
    }
  }, [open, status.can_back_up]);

  const from = source ? targetOf(status, source) : undefined;
  const to = source ? targetOf(status, other(source)) : undefined;
  const warning = source && replace ? overwriteWarning(status, source) : null;
  const labelOf = (t: DatabaseTarget) => targetOf(status, t)?.label ?? t;

  return (
    <dialog ref={dialog} className={styles.dialog} aria-labelledby={`${id}-title`} onClose={onClose} onCancel={onClose}>
      {source ? (
        <>
          <h2 id={`${id}-title`} className={styles.dialogTitle}>
            {replace ? (
              <>
                Replace {to?.label}&rsquo;s library with {from?.label}&rsquo;s?
              </>
            ) : (
              <>
                Add {from?.label}&rsquo;s new work to {to?.label}?
              </>
            )}
          </h2>
          <div className={styles.route}>
            <Side role="Copied from" target={from} />
            <span className={styles.arrow} aria-hidden="true">→</span>
            <Side role={replace ? 'Replaced' : 'Added to'} target={to} />
          </div>
          <p className={styles.muted}>
            {replace ? (
              <>
                Every document, note, highlight, study item, collection and reading position on {to?.label} is replaced by{' '}
            {from?.label}&rsquo;s, in one go: if anything fails halfway, {to?.label} is left exactly as it was. Files in{' '}
            <code>library/</code> and the search index stay as they are; a snapshot (below) carries the files too.
              </>
            ) : (
              <>
                Documents, notes, highlights and the rest that {to?.label} does not have yet are added; everything already on{' '}
                {to?.label} stays exactly as it is, even where {from?.label} has a different version. All in one go: if anything
                fails halfway, {to?.label} is left as it was. Files in <code>library/</code> and the search index are not copied.
              </>
            )}
          </p>
          {warning ? (
            <p className={styles.warning} role="alert">
              {warning}
            </p>
          ) : null}
          <label className={styles.backup}>
            <input type="checkbox" checked={replace} disabled={busy} onChange={(e) => setReplace(e.target.checked)} />
            <span>
              Replace everything on {to?.label} instead
              <small>Makes it an exact copy of {from?.label}; whatever is only on {to?.label} is lost.</small>
            </span>
          </label>
          <label className={styles.backup}>
            <input type="checkbox" checked={backup} disabled={!status.can_back_up || busy} onChange={(e) => setBackup(e.target.checked)} />
            <span>
              Back up {to?.label} first
              <small>
                {status.can_back_up
                  ? 'Recommended. Saved under .backups/database/; pg_restore --data-only reads it back.'
                  : 'pg_dump is not installed, so no backup can be made.'}
              </small>
            </span>
          </label>
          <form method="dialog" className={styles.actions}>
            <button type="submit" className={styles.secondary} onClick={onClose} disabled={busy}>
              Cancel
            </button>
            <button
              type="button"
              className={warning ? styles.danger : styles.primary}
              disabled={busy}
              onClick={() => onConfirm(backup, replace ? 'mirror' : 'append')}
            >
              {busy ? 'Starting…' : syncVerb(source, labelOf)}
            </button>
          </form>
        </>
      ) : null}
    </dialog>
  );
}
