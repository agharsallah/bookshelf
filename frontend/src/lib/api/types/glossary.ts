/** The glossary (docs/GLOSSARY.md), mirroring `backend/app/schemas/glossary.py`. */

/** A hard word: every spelling it is recognised by, and what it means in easy words. */
export interface GlossaryWord {
  /** Stable: the word's address on the glossary page. */
  key: string;
  term: string;
  names: string[];
  meaning: string;
  example: string;
}

/** What a page carries to mark a word: its explanation is asked for when you point at it. */
export interface MarkedWord extends Pick<GlossaryWord, 'key' | 'names'> {
  /** Only where the page shows it outright. */
  meaning?: string;
}

/** A paper that uses the word: on Discover (`paper_id`) or on the shelf (`slug`). */
export interface GlossaryPaper {
  title: string;
  paper_id: string | null;
  slug: string | null;
}

export interface GlossaryEntry extends GlossaryWord {
  /** The first few of `paper_count`. */
  papers: GlossaryPaper[];
  paper_count: number;
}

export interface Glossary {
  entries: GlossaryEntry[];
  /** Papers whose words were not looked at yet. */
  unread: number;
}
