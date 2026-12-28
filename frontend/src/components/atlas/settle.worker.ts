/** Settles the map's first layout off the page's thread (`./settle`). */
import { settledPlaces, type SettleRequest } from './settle';

self.onmessage = ({ data }: MessageEvent<SettleRequest>) => {
  const places = settledPlaces(data);
  self.postMessage(places, { transfer: [places.buffer] });
};
