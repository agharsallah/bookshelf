/**
 * The interests form: a draft you can type into, checked with the backend's limits
 * (app/discovery/domain/interests.py) so a mistake shows beside its field, and reduced to
 * the fields that changed when it is saved.
 */
import { PROVEN_MONTHS, type Goal, type Interests, type Topic } from '../api/types/discover';

export const LIMITS = { goals: 5, topics: 12, categories: 20, keywords: 40, authors: 60, perRun: 15, word: 80, description: 500, detail: 600 } as const;

/** Numbers stay text while you type. */
export type InterestsDraft = Omit<Interests, 'new_per_run' | 'proven_per_run'> & { new_per_run: string; proven_per_run: string };

/** Messages by field; a topic's are at `topics.<index>.name`, a goal's at `goals.<index>.title`. */
export type FieldErrors = Record<string, string>;

export function toDraft(interests: Interests): InterestsDraft {
  return { ...interests, new_per_run: String(interests.new_per_run), proven_per_run: String(interests.proven_per_run) };
}

export function fromDraft(draft: InterestsDraft): Interests {
  return {
    ...draft,
    topics: draft.topics.map((t) => ({ name: t.name.trim(), description: t.description.trim() })),
    goals: draft.goals.map((g) => ({ title: g.title.trim(), detail: g.detail.trim() })),
    new_per_run: Number(draft.new_per_run),
    proven_per_run: Number(draft.proven_per_run),
  };
}

const CATEGORY = /^[a-z-]+(\.[A-Za-z-]{2,17})?$/;
const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;
const sameWord = (a: string) => a.trim().replace(/\s+/g, ' ').toLowerCase();

export type ChipField = 'categories' | 'boost_keywords' | 'block_keywords' | 'authors';

const CHIP_LIMIT: Record<ChipField, number> = {
  categories: LIMITS.categories,
  boost_keywords: LIMITS.keywords,
  block_keywords: LIMITS.keywords,
  authors: LIMITS.authors,
};

/** Why `value` cannot join the list, or null when it can. */
export function chipProblem(field: ChipField, value: string, current: readonly string[]): string | null {
  const word = value.trim();
  if (!word) return 'Type something first.';
  if (current.length >= CHIP_LIMIT[field]) return `The list is full: ${CHIP_LIMIT[field]} at most.`;
  if (current.some((c) => sameWord(c) === sameWord(word))) return `“${word}” is already in the list.`;
  if (field === 'categories') return CATEGORY.test(word) ? null : `“${word}” is not an arXiv category. They look like cs.AI or stat.ML.`;
  return word.length > LIMITS.word ? `Keep it under ${LIMITS.word} characters.` : null;
}

function perRunError(text: string): string | null {
  return /^\d+$/.test(text.trim()) && Number(text) <= LIMITS.perRun ? null : `Use a whole number from 0 to ${LIMITS.perRun}.`;
}

function topicErrors(topics: readonly Topic[]): FieldErrors {
  const errors: FieldErrors = {};
  if (topics.length === 0) errors.topics = 'Keep at least one topic.';
  if (topics.length > LIMITS.topics) errors.topics = `Use ${LIMITS.topics} topics at most.`;
  topics.forEach((topic, i) => {
    const name = sameWord(topic.name);
    if (!name) errors[`topics.${i}.name`] = 'Give the topic a name.';
    else if (topic.name.trim().length > LIMITS.word) errors[`topics.${i}.name`] = `Keep the name under ${LIMITS.word} characters.`;
    else if (topics.findIndex((t) => sameWord(t.name) === name) < i) errors[`topics.${i}.name`] = 'Another topic has this name.';
    if (topic.description.trim().length > LIMITS.description) errors[`topics.${i}.description`] = `Keep it under ${LIMITS.description} characters.`;
  });
  return errors;
}

function goalErrors(goals: readonly Goal[], topics: readonly Topic[]): FieldErrors {
  const errors: FieldErrors = {};
  goals.forEach((goal, i) => {
    const title = sameWord(goal.title);
    if (!title) errors[`goals.${i}.title`] = 'Give the goal a name.';
    else if (goal.title.trim().length > LIMITS.word) errors[`goals.${i}.title`] = `Keep it under ${LIMITS.word} characters, and say more beside it.`;
    else if (goals.findIndex((g) => sameWord(g.title) === title) < i) errors[`goals.${i}.title`] = 'Another goal has this name.';
    else if (topics.some((t) => sameWord(t.name) === title)) errors[`goals.${i}.title`] = 'A topic has this name.';
    if (goal.detail.trim().length > LIMITS.detail) errors[`goals.${i}.detail`] = `Keep it under ${LIMITS.detail} characters.`;
  });
  return errors;
}

export function validate(draft: InterestsDraft): FieldErrors {
  const errors = { ...topicErrors(draft.topics), ...goalErrors(draft.goals, draft.topics) };
  if (!TIME.test(draft.run_at)) errors.run_at = 'Set a time, like 07:00.';
  if (draft.categories.length === 0) errors.categories = 'Keep at least one category: it is where new papers come from.';
  for (const field of ['new_per_run', 'proven_per_run'] as const) {
    const problem = perRunError(draft[field]);
    if (problem) errors[field] = problem;
  }
  if (!errors.new_per_run && !errors.proven_per_run && Number(draft.new_per_run) + Number(draft.proven_per_run) < 1) {
    errors.new_per_run = 'A digest needs at least one paper, new or proven.';
  }
  if (!PROVEN_MONTHS.some((m) => m === draft.proven_months)) errors.proven_months = 'Choose one of the periods.';
  return errors;
}

/** Only the fields that differ from what is saved: what `PATCH` sends. */
export function changedFields(saved: Interests, draft: InterestsDraft): Partial<Interests> {
  const next = fromDraft(draft);
  const changed = (Object.keys(next) as (keyof Interests)[]).filter((key) => JSON.stringify(next[key]) !== JSON.stringify(saved[key]));
  return Object.fromEntries(changed.map((key) => [key, next[key]]));
}

/** The field an API refusal is about (`interests.topics.0.name: …`), with its message. */
export function serverFieldError(message: string): FieldErrors {
  const match = /^interests\.([a-z_]+(?:\.\d+\.[a-z_]+)?)[^:]*:\s*(.+)$/s.exec(message);
  return match?.[1] && match[2] ? { [match[1]]: match[2] } : {};
}
