/**
 * Runs `start` once `el` is on screen or about a screenful away: for what is costly to
 * draw and often never scrolled to. Without IntersectionObserver it runs at once. Returns
 * a function that calls it off.
 */
export function whenNear(el: Element, start: () => void, margin = '100% 0px'): () => void {
  if (typeof IntersectionObserver === 'undefined') {
    start();
    return () => undefined;
  }
  const observer = new IntersectionObserver(
    (entries) => {
      if (!entries.some((entry) => entry.isIntersecting)) return;
      observer.disconnect();
      start();
    },
    { rootMargin: margin },
  );
  observer.observe(el);
  return () => observer.disconnect();
}
