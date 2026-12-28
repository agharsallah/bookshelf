/**
 * The chapter strip's link follows the pointer (ChapterStrip): over a segment it leads to
 * that chapter and says its name, so a click, a middle click or "copy link" all mean the
 * chapter you see under the pointer. One listener on the document serves every strip.
 */
const STRIP = '[data-chapter-strip]';

export function followStrips(doc: Document = document): void {
  const aim = (event: PointerEvent) => {
    const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>(`${STRIP} > a`) : null;
    if (!link) return;
    const segments = [...(link.parentElement?.querySelectorAll<HTMLElement>('li') ?? [])];
    // The gaps between segments belong to the one before.
    const under = segments.findLast((li) => li.getBoundingClientRect().left <= event.clientX) ?? segments[0];
    if (!under?.dataset.href) return;
    link.href = under.dataset.href;
    link.title = under.dataset.title ?? '';
    for (const li of segments) li.toggleAttribute('data-pointed', li === under);
  };
  const leave = (event: PointerEvent) => {
    const link = event.target instanceof Element ? event.target.closest(`${STRIP} > a`) : null;
    for (const li of link?.parentElement?.querySelectorAll('[data-pointed]') ?? []) li.removeAttribute('data-pointed');
  };
  // Down as well: a tap has no move before it.
  doc.addEventListener('pointermove', aim, { passive: true });
  doc.addEventListener('pointerdown', aim, { passive: true, capture: true });
  doc.addEventListener('pointerout', leave, { passive: true });
}
