/** Mounts the command palette over the page, and takes it away again when it closes. */
import { flushSync } from 'react-dom';
import { createRoot } from 'react-dom/client';
import { CommandPalette } from './CommandPalette';

let close: (() => void) | null = null;

/** Opens the palette, or closes it when it is open. Focus goes back to where it was. */
export function togglePalette(): void {
  if (close) {
    close();
    return;
  }
  const returnTo = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  // Straight under <body>: the masthead's stacking context would trap a fixed overlay.
  const host = document.body.appendChild(document.createElement('div'));
  const root = createRoot(host);
  close = () => {
    close = null;
    document.removeEventListener('astro:before-swap', leave);
    root.unmount();
    host.remove();
    returnTo?.focus();
  };
  const leave = () => close?.();
  document.addEventListener('astro:before-swap', leave);
  // Now, not on the next frame: what you type right after the shortcut belongs in it.
  flushSync(() => root.render(<CommandPalette onClose={leave} />));
}
