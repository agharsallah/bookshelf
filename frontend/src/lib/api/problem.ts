/** What went wrong with a request, as plain data: `components/common/Problem` shows it. */
import { ApiError } from './errors';

export interface ProblemInfo {
  message: string;
  requestId: string | null;
  code: string;
  status: number;
}

/** Plain data for any thrown value (serialisable, so it can cross into an island). */
export function problemOf(error: unknown): ProblemInfo {
  if (error instanceof ApiError) {
    return { message: error.message, requestId: error.requestId, code: error.code, status: error.status };
  }
  return {
    message: error instanceof Error ? error.message : 'Something went wrong.',
    requestId: null,
    code: 'unknown',
    status: 0,
  };
}
