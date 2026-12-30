/**
 * Where the glossary's words stand in a text. The backend finds them the same way
 * (`backend/app/glossary/domain/names.py`); `contracts/glossary-names.cases.json` keeps the two in step.
 */

export interface Piece<W> {
  text: string;
  /** Set when this piece is a hard word. */
  word: W | null;
}

interface Named {
  names: readonly string[];
}

const WORD = /[\p{L}\p{N}]+[+#]*/gu;
/** What may stand between two words of one name: spaces and hyphens, or the dot of `tf.idf`. */
const GAP = /^(?:[\s\u2010-\u2013-]*|[.&/'\u2019])$/;

const letters = (name: string) => name.replace(/[^\p{L}\p{N}+#]/gu, '');

/** `Fine-tuning`, `fine tuning` and `finetuning` are one word, and so are `LLM` and `LLMs`. */
function keyOf(name: string): string {
  const plain = letters(name.normalize('NFKC').toLowerCase());
  return plain.length > 3 && /[^s]s$/.test(plain) ? plain.slice(0, -1) : plain;
}

/** `RAG`, `LoRA` and `GPT-4` count only in their own capitals: `rag` is another word. */
const asWritten = (name: string) => !name.includes(' ') && /\p{Lu}/u.test(name.slice(1));

interface Table<W> {
  names: ReadonlyMap<string, { name: string; word: W }>;
  /** The most words of a text that can be one name. */
  longest: number;
}

// Made once for a list, however many texts it is held against.
const tables = new WeakMap<readonly Named[], Table<unknown>>();

function tableOf<W extends Named>(words: readonly W[]): Table<W> {
  let table = tables.get(words) as Table<W> | undefined;
  if (!table) {
    const all = words.flatMap((word) => word.names.map((name) => ({ name, word })));
    // One more than the longest name has: `fine tuning` is `finetuning` in two words.
    const longest = 1 + Math.max(0, ...all.map(({ name }) => name.match(WORD)?.length ?? 0));
    table = { names: new Map(all.map((entry) => [keyOf(entry.name), entry])), longest };
    tables.set(words, table);
  }
  return table;
}

/** The word this run of a text is; `losses` is filed under `loss`. */
function named<W>(run: string, { names }: Table<W>): W | null {
  for (const text of [run, run.replace(/es$/i, '')]) {
    const found = names.get(keyOf(text));
    if (found && (!asWritten(found.name) || letters(run).startsWith(letters(found.name)))) return found.word;
  }
  return null;
}

/** The text in pieces, its hard words set apart; joined together they are the text again. */
export function pieces<W extends Named>(text: string, words: readonly W[]): Piece<W>[] {
  if (words.length === 0) return text ? [{ text, word: null }] : [];
  const table = tableOf(words);
  const tokens = [...text.matchAll(WORD)].map((m) => ({ start: m.index, end: m.index + m[0].length }));
  const out: Piece<W>[] = [];
  let from = 0;
  for (let at = 0; at < tokens.length; at += 1) {
    const start = tokens[at]?.start ?? 0;
    // Every run of words from here that could be one name, the longest tried first.
    const ends: number[] = [];
    for (let i = at; i < tokens.length && ends.length < table.longest; i += 1) {
      const token = tokens[i];
      if (!token || (i > at && !GAP.test(text.slice(ends.at(-1), token.start)))) break;
      ends.push(token.end);
    }
    for (let run = ends.length; run > 0; run -= 1) {
      const end = ends[run - 1];
      const word = named(text.slice(start, end), table);
      if (!word || end === undefined) continue;
      if (start > from) out.push({ text: text.slice(from, start), word: null });
      out.push({ text: text.slice(start, end), word });
      from = end;
      at += run - 1;
      break;
    }
  }
  if (from < text.length) out.push({ text: text.slice(from), word: null });
  return out;
}

/** The words that stand in any of the texts. */
export function wordsIn<W extends Named>(texts: readonly (string | null | undefined)[], words: readonly W[]): W[] {
  const found = new Set(texts.flatMap((text) => (text ? pieces(text, words).flatMap((p) => p.word ?? []) : [])));
  return words.filter((word) => found.has(word));
}
