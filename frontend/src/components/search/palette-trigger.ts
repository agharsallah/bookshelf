/**
 * Opens the command palette from the masthead's button or ⌘K / Ctrl-K, loading it on the
 * way. It is fetched ahead once the page has loaded and gone quiet, or when the pointer or
 * the focus reaches the button, so opening it rarely waits.
 */
import { onPage } from '../../lib/page';
import { isPaletteShortcut } from './palette';

export const TRIGGER = '[data-palette]';

/** Long enough after the page's load for its own content and scripts to have gone first. */
const SETTLED_MS = 2500;
const whenQuiet = (run: () => void) =>
  setTimeout(() => ('requestIdleCallback' in window ? requestIdleCallback(run) : run()), SETTLED_MS);

export function watchPalette(load: () => Promise<() => void>): void {
  // A failed fetch (offline for a moment) is tried again the next time you ask.
  let loading: Promise<() => void> | null = null;
  const fetched = () =>
    (loading ??= load().catch((error: unknown) => {
      loading = null;
      throw error;
    }));
  const ahead = () => void fetched().catch(() => undefined);
  const toggle = () => void fetched().then((open) => open(), () => undefined);

  document.addEventListener('keydown', (event) => {
    if (!isPaletteShortcut(event)) return;
    event.preventDefault();
    toggle();
  });
  onPage((signal) => {
    const button = document.querySelector<HTMLButtonElement>(TRIGGER);
    button?.addEventListener('click', toggle, { signal });
    button?.addEventListener('pointerenter', ahead, { signal, once: true });
    button?.addEventListener('focus', ahead, { signal, once: true });
  });
  if (document.readyState === 'complete') whenQuiet(ahead);
  else window.addEventListener('load', () => whenQuiet(ahead), { once: true });
}
