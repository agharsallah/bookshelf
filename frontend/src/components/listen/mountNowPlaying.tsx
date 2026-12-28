/** Puts the now-playing bar in the layout's persistent element, for the rest of the visit. */
import { createRoot } from 'react-dom/client';
import { NowPlayingBar } from './NowPlayingBar';

export function mountNowPlaying(host: HTMLElement): void {
  createRoot(host).render(<NowPlayingBar />);
}
