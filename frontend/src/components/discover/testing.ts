/**
 * A job stream tests can drive: mock `useJobStream` with `streamMock`, then `emit` jobs as
 * the server would.
 */
import { act } from '@testing-library/react';
import { useSyncExternalStore } from 'react';
import type { JobPublic } from '../../lib/api/types/jobs';

let jobs: Record<string, JobPublic> = {};
const listeners = new Set<() => void>();

const put = (job: JobPublic) => {
  jobs = { ...jobs, [job.id]: job };
  for (const listener of listeners) listener();
};

export const streamMock = {
  useJobStream: () => ({
    status: 'live',
    queue: null,
    track: put,
    jobs: useSyncExternalStore(
      (listener) => {
        listeners.add(listener);
        return () => listeners.delete(listener);
      },
      () => jobs,
    ),
  }),
};

export const emit = (job: JobPublic) => act(() => put(job));

export function resetStream() {
  jobs = {};
}

/** A promise settled by hand, to look at what shows while a request is on its way. */
export function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}
