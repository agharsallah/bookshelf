import { afterEach, describe, expect, it, vi } from 'vitest';
import { whenNear } from './when-near';

afterEach(() => vi.unstubAllGlobals());

/** An observer the test can bring things into view of. */
function stubObserver() {
  const seen: { see: (isIntersecting: boolean) => void; off: boolean }[] = [];
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      private readonly record;
      constructor(callback: (entries: { isIntersecting: boolean }[]) => void) {
        this.record = { off: false, see: (isIntersecting: boolean) => !this.record.off && callback([{ isIntersecting }]) };
        seen.push(this.record);
      }
      observe() {
        this.record.off = false;
      }
      disconnect() {
        this.record.off = true;
      }
    },
  );
  return seen;
}

const el = {} as Element;

describe('whenNear', () => {
  it('starts once, when the element comes near', () => {
    const [seen, start] = [stubObserver(), vi.fn()];
    whenNear(el, start);
    seen[0]?.see(false);
    expect(start).not.toHaveBeenCalled();
    seen[0]?.see(true);
    seen[0]?.see(true);
    expect(start).toHaveBeenCalledOnce();
  });

  it('never starts once called off', () => {
    const [seen, start] = [stubObserver(), vi.fn()];
    whenNear(el, start)();
    seen[0]?.see(true);
    expect(start).not.toHaveBeenCalled();
  });

  it('starts at once where nothing can be observed', () => {
    vi.stubGlobal('IntersectionObserver', undefined);
    const start = vi.fn();
    whenNear(el, start);
    expect(start).toHaveBeenCalledOnce();
  });
});
