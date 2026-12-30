import { describe, expect, it, vi } from 'vitest';
import { DEFAULT_PREFS, type ReaderPrefs } from './prefs';
import { runReaderAction, type ReaderControls } from './readerActions';

function controls(over: Partial<ReaderControls> = {}) {
  let prefs: ReaderPrefs = { ...DEFAULT_PREFS };
  const on: ReaderControls = {
    focus: false,
    salienceOn: false,
    continuous: false,
    wide: true,
    narrow: false,
    setPrefs: (change) => {
      prefs = { ...prefs, ...change(prefs) };
    },
    toggleFullscreen: vi.fn(),
    toggleContents: vi.fn(),
    switchView: vi.fn(),
    nextIdea: vi.fn(),
    toggleListening: vi.fn(),
    openRecall: vi.fn(),
    togglePasses: vi.fn(),
    openHelp: vi.fn(),
    ...over,
  };
  return { on, prefs: () => prefs };
}

describe('runReaderAction', () => {
  it('shows the contents rail where it fits, and the popover where it does not', () => {
    const wide = controls();
    runReaderAction('contents', wide.on);
    expect(wide.prefs().contents).toBe(!DEFAULT_PREFS.contents);
    expect(wide.on.toggleContents).not.toHaveBeenCalled();

    const small = controls({ wide: false });
    runReaderAction('contents', small.on);
    expect(small.prefs().contents).toBe(DEFAULT_PREFS.contents);
    expect(small.on.toggleContents).toHaveBeenCalledOnce();
  });

  it('switches the view instead of the pane on a narrow screen', () => {
    const { on, prefs } = controls({ narrow: true });
    runReaderAction('pane', on);
    expect(on.switchView).toHaveBeenCalledOnce();
    expect(prefs()).toEqual(DEFAULT_PREFS);
  });

  it('leaves focus mode when the pane is asked for', () => {
    const { on, prefs } = controls();
    runReaderAction('focus', on);
    runReaderAction('pane', on);
    expect(prefs()).toMatchObject({ focus: false, pane: true });
  });

  it('does not listen or recall while chapters are added below', () => {
    const { on } = controls({ continuous: true });
    runReaderAction('listen', on);
    runReaderAction('recall', on);
    expect(on.toggleListening).not.toHaveBeenCalled();
    expect(on.openRecall).not.toHaveBeenCalled();
  });
});
