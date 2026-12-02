/**
 * How the queue is steered (`QueueStatus.kinds` and the book lists), for the steering panel
 * and the documents panel: which kinds to list (those with queued work, and any already
 * steered), what each may be set to, how they group by stage, where each book stands (first,
 * focused, held, or waiting outside a focus), and each active choice as a chip that undoes
 * it. Pure.
 */
import { JOB_KINDS, type JobKind, type KindMode, type QueueControlsUpdate, type QueueStatus } from '../../lib/api/types/jobs';
import { KIND_LABELS, STAGES } from './model';

export interface SteeringRow {
  kind: JobKind;
  label: string;
  queued: number;
  mode: KindMode | null;
  /** Skipping is offered only where the stage moves on without the kind. */
  skippable: boolean;
}

export const MODE_WORDS: Record<KindMode, string> = { first: 'first', hold: 'on hold', skip: 'skipped' };

/** Kinds with queued work or already steered; with `all`, every kind (Settings lists them all). */
export function steeringRows(queue: QueueStatus, { all = false }: { all?: boolean } = {}): SteeringRow[] {
  const modes = queue.kinds ?? {};
  const queued = queue.queued_kinds ?? {};
  const skippable = new Set(queue.skippable_kinds ?? []);
  return JOB_KINDS.filter((kind) => all || (queued[kind] ?? 0) > 0 || modes[kind]).map((kind) => ({
    kind,
    label: KIND_LABELS[kind],
    queued: queued[kind] ?? 0,
    mode: modes[kind] ?? null,
    skippable: skippable.has(kind),
  }));
}

export interface SteeringGroup {
  label: string;
  rows: SteeringRow[];
}

/** Rows under their book stage (Parse, Enrich, Distil…), the rest under "Papers and other". */
export function steeringGroups(rows: readonly SteeringRow[]): SteeringGroup[] {
  const groups = STAGES.map((stage) => ({ label: stage.label, rows: rows.filter((r) => stage.kinds.includes(r.kind)) }));
  const staged = new Set(STAGES.flatMap((stage) => stage.kinds));
  groups.push({ label: 'Papers and other', rows: rows.filter((r) => !staged.has(r.kind)) });
  return groups.filter((g) => g.rows.length > 0);
}

export type SteeringTone = KindMode | 'focus';

export interface SteeringChip {
  key: string;
  text: string;
  tone: SteeringTone;
  /** The update that undoes this one choice. */
  clear: QueueControlsUpdate;
}

/** Past this many held books, one chip stands for them all (it releases every one). */
export const HELD_CHIPS = 3;

/** Each active choice as a chip that can be undone on its own: the focus, kinds, then books. */
export function steeringChips(queue: QueueStatus, titleOf: (id: string) => string): SteeringChip[] {
  const { focus, held } = bookLists(queue);
  const focused = focus.map((id) => ({
    key: `focus:${id}`,
    text: `Focus: ${titleOf(id)}`,
    tone: 'focus' as const,
    clear: { focus_documents: focus.filter((d) => d !== id) },
  }));
  const holds =
    held.length > HELD_CHIPS
      ? [{ key: 'held:all', text: `${held.length} books on hold`, tone: 'hold' as const, clear: { held_documents: [] } }]
      : held.map((id) => ({
          key: `held:${id}`,
          text: `${titleOf(id)} on hold`,
          tone: 'hold' as const,
          clear: { held_documents: held.filter((d) => d !== id) },
        }));
  const kinds = (Object.entries(queue.kinds ?? {}) as [JobKind, KindMode][]).map(([kind, mode]) => ({
    key: `kind:${kind}`,
    text: `${KIND_LABELS[kind]} ${MODE_WORDS[mode]}`,
    tone: mode,
    clear: { kinds: { [kind]: null } },
  }));
  const first = queue.first_documents ?? [];
  const books = first.map((id) => ({
    key: `book:${id}`,
    text: `${titleOf(id)} first`,
    tone: 'first' as const,
    clear: { first_documents: first.filter((d) => d !== id) },
  }));
  return [...focused, ...kinds, ...books, ...holds];
}

/** The queue's book lists, empty when there is no queue to read. */
export interface BookLists {
  first: readonly string[];
  held: readonly string[];
  focus: readonly string[];
}

export function bookLists(queue: QueueStatus | null | undefined): BookLists {
  return { first: queue?.first_documents ?? [], held: queue?.held_documents ?? [], focus: queue?.focus_documents ?? [] };
}

/** `focused` and `free` run; `held` and `outside` (a focus is on another book) wait. */
export type BookStanding = 'focused' | 'held' | 'outside' | 'free';

export function bookStanding(lists: BookLists, id: string): BookStanding {
  if (lists.focus.includes(id)) return 'focused';
  if (lists.held.includes(id)) return 'held';
  return lists.focus.length > 0 ? 'outside' : 'free';
}

export const bookWaits = (lists: BookLists, id: string) => {
  const standing = bookStanding(lists, id);
  return standing === 'held' || standing === 'outside';
};

export type BookAction = 'first' | 'unfirst' | 'focus' | 'unfocus' | 'hold' | 'release';

/** The `PATCH /jobs/queue` body for one action on one book (the server keeps a book from
 * being both held and focused). */
export function bookUpdate(lists: BookLists, id: string, action: BookAction): QueueControlsUpdate {
  const without = (ids: readonly string[]) => ids.filter((d) => d !== id);
  switch (action) {
    case 'first':
      return { first_documents: [...without(lists.first), id] };
    case 'unfirst':
      return { first_documents: without(lists.first) };
    case 'focus':
      return { focus_documents: [...without(lists.focus), id] };
    case 'unfocus':
      return { focus_documents: without(lists.focus) };
    case 'hold':
      return { held_documents: [...without(lists.held), id] };
    case 'release':
      return { held_documents: without(lists.held) };
  }
}

/** Settings → Job kinds: every kind, including those with nothing queued. */
export const QUEUE_SETTINGS_HREF = '/settings#queue-kinds';
/** Where a kind's mode is set in Settings: `/settings#queue-kind-describe_figure`. */
export const kindSettingsId = (kind: JobKind) => `queue-kind-${kind}`;
export const kindSettingsHref = (kind: JobKind) => `/settings#${kindSettingsId(kind)}`;
