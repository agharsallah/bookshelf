import type { GlossaryWord } from '../../lib/api/types/glossary';

/**
 * The explanation of a hard word (`Explained.tsx`), in one small card for the whole page. It
 * opens when the pointer rests on a word or the keyboard reaches it, stays while the pointer is
 * on the word or the card, and closes on Escape. On a touch screen the first tap opens it and
 * the second follows the link to the glossary. An explanation is asked for once, when it is first
 * needed; one that does not come leaves the word a plain link.
 */
const WORD = 'a.hard-word';
const TIP_ID = 'word-tip';
const OPEN_MS = 120;
const CLOSE_MS = 160;
const MARGIN = 8;

/** Asks for a word's explanation. */
export type Explain = (key: string) => Promise<GlossaryWord>;

const wordAt = (target: EventTarget | null) => (target instanceof Element ? target.closest<HTMLAnchorElement>(WORD) : null);

function fill(tip: HTMLElement, { term, meaning, example }: GlossaryWord) {
  const line = (className: string, text: string) => {
    const p = tip.ownerDocument.createElement('p');
    p.className = className;
    p.textContent = text;
    return p;
  };
  tip.replaceChildren(line('word-tip-term', term), line('word-tip-meaning', meaning), line('word-tip-example', example));
}

/** Under the word's first line, or above it when there is no room; never past the window's edge. */
function place(tip: HTMLElement, word: HTMLElement) {
  const at = word.getClientRects()[0] ?? word.getBoundingClientRect();
  const { offsetWidth: width, offsetHeight: height } = tip;
  const { clientWidth, clientHeight } = tip.ownerDocument.documentElement;
  const below = at.bottom + MARGIN;
  const fits = below + height <= clientHeight || at.top - MARGIN - height < 0;
  tip.style.left = `${Math.max(MARGIN, Math.min(at.left, clientWidth - width - MARGIN))}px`;
  tip.style.top = `${fits ? below : at.top - MARGIN - height}px`;
}

export function wordTips(doc: Document, explain: Explain, signal?: AbortSignal): void {
  const explanations = new Map<string, Promise<GlossaryWord | null>>();
  const explanationOf = (word: HTMLElement) => {
    const key = word.dataset.word ?? '';
    const asked =
      explanations.get(key) ??
      explain(key).catch(() => {
        explanations.delete(key); // the next look asks again
        return null;
      });
    explanations.set(key, asked);
    return asked;
  };
  let tip: HTMLElement | null = null;
  /** The word whose explanation is open, or on its way. */
  let shown: HTMLElement | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let touched = false;

  const close = () => {
    clearTimeout(timer);
    shown?.removeAttribute('aria-describedby');
    shown = null;
    tip?.remove();
  };
  const open = async (word: HTMLElement) => {
    clearTimeout(timer);
    if (shown === word) return;
    close();
    shown = word;
    const explanation = await explanationOf(word);
    if (shown !== word) return; // you moved on
    if (!explanation) {
      shown = null;
      return;
    }
    if (!tip) {
      tip = doc.createElement('div');
      tip.id = TIP_ID;
      tip.className = 'word-tip';
      tip.role = 'tooltip';
    }
    fill(tip, explanation);
    // Beside the word, so a dialog over the page does not cover it.
    (word.closest('dialog') ?? doc.body).append(tip);
    place(tip, word);
    word.setAttribute('aria-describedby', TIP_ID);
  };
  const later = (then: () => void, ms: number) => {
    clearTimeout(timer);
    timer = setTimeout(then, ms);
  };
  const on = <K extends keyof DocumentEventMap>(type: K, then: (event: DocumentEventMap[K]) => void, capture = false) =>
    doc.addEventListener(type, then, { signal, capture });

  on('pointerover', (event) => {
    if (event.pointerType === 'touch') return;
    const word = wordAt(event.target);
    if (word) {
      void explanationOf(word); // on its way while the pointer settles
      later(() => void open(word), OPEN_MS);
    }
    else if (event.target instanceof Node && tip?.contains(event.target)) clearTimeout(timer);
    else if (shown && shown !== doc.activeElement) later(close, CLOSE_MS);
    else clearTimeout(timer);
  });
  on('pointerdown', (event) => {
    touched = event.pointerType === 'touch';
  });
  on('focusin', (event) => {
    const word = wordAt(event.target);
    // A tap focuses the link before its click, which opens the card itself.
    if (word && !touched) void open(word);
    else if (!word) close();
  });
  on('focusout', (event) => {
    if (wordAt(event.target)) close();
  });
  on(
    'click',
    (event) => {
      const word = wordAt(event.target);
      if (touched && word && shown !== word) {
        event.preventDefault();
        event.stopPropagation(); // before the page's router follows the link
        void open(word);
      } else if (word || !(event.target instanceof Node && tip?.contains(event.target))) close();
      touched = false;
    },
    true,
  );
  on('keydown', (event) => {
    if (event.key === 'Escape' && shown) close();
  });
  on('scroll', close, true);
}
