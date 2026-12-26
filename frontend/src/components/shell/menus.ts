/**
 * The masthead's menus are `<details name>`: the browser opens them and keeps one open at
 * a time. This adds what `<details>` lacks as a menu: closing on Escape (focus returns to
 * the menu's button), on a click outside, and when focus moves on.
 */
export function closableMenus(nav: HTMLElement, signal: AbortSignal): void {
  const doc = nav.ownerDocument;
  const openMenu = () => nav.querySelector<HTMLDetailsElement>('details[open]');

  /** Close the open menu unless `target` is inside it. */
  const closeOutside = (target: EventTarget | null) => {
    const menu = openMenu();
    if (menu && !menu.contains(target as Node | null)) menu.open = false;
  };

  doc.addEventListener('click', (event) => closeOutside(event.target), { signal });
  nav.addEventListener(
    'focusout',
    // No related target means focus left the window or hit something unfocusable: a click handles that.
    (event) => event.relatedTarget && closeOutside(event.relatedTarget),
    { signal },
  );
  doc.addEventListener(
    'keydown',
    (event) => {
      const menu = event.key === 'Escape' ? openMenu() : null;
      if (!menu) return;
      menu.open = false;
      menu.querySelector('summary')?.focus();
    },
    { signal },
  );
}
