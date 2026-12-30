/**
 * What each shortcut or toolbar action does. `contents` and `pane` fall back to the popover
 * and the view switch where the panes don't fit.
 */
import { clampSize, type ReaderPrefs } from './prefs';
import type { ReaderAction } from './shortcuts';

export interface ReaderControls {
  focus: boolean;
  salienceOn: boolean;
  /** Listening and recall work on one chapter: they are off while chapters are added below. */
  continuous: boolean;
  /** The contents rail fits beside the text. */
  wide: boolean;
  /** One pane shows at a time. */
  narrow: boolean;
  setPrefs: (change: (prefs: ReaderPrefs) => Partial<ReaderPrefs>) => void;
  toggleFullscreen: () => void;
  toggleContents: () => void;
  switchView: () => void;
  nextIdea: () => void;
  toggleListening: () => void;
  openRecall: () => void;
  togglePasses: () => void;
  openHelp: () => void;
}

export function runReaderAction(action: ReaderAction, on: ReaderControls): void {
  switch (action) {
    case 'focus':
      return on.setPrefs((p) => ({ focus: !p.focus }));
    case 'fullscreen':
      return on.toggleFullscreen();
    case 'contents':
      return !on.focus && on.wide ? on.setPrefs((p) => ({ contents: !p.contents })) : on.toggleContents();
    case 'pane':
      return on.narrow ? on.switchView() : on.setPrefs((p) => (p.focus ? { focus: false, pane: true } : { pane: !p.pane }));
    case 'semantic':
      return on.setPrefs((p) => ({ semantic: !p.semantic }));
    case 'salience':
      return on.setPrefs((p) => ({ salience: !p.salience }));
    case 'nextIdea':
      return on.salienceOn ? on.nextIdea() : undefined;
    case 'spotlight':
      return on.setPrefs((p) => ({ spotlight: !p.spotlight }));
    case 'listen':
      return on.continuous ? undefined : on.toggleListening();
    case 'recall':
      return on.continuous ? undefined : on.openRecall();
    case 'passes':
      return on.togglePasses();
    case 'help':
      return on.openHelp();
    case 'bigger':
    case 'smaller':
      return on.setPrefs((p) => ({ size: clampSize(p.size + (action === 'bigger' ? 1 : -1)) }));
  }
}
