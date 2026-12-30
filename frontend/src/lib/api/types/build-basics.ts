/** What a build and the repository it goes into both speak of. */
export const BUILD_TOOLCHAINS = ['python', 'node', 'static'] as const;
export type BuildToolchain = (typeof BUILD_TOOLCHAINS)[number];

export interface PreflightCheck {
  key: string;
  ok: boolean;
  level: 'error' | 'warning';
  message: string;
  /** What to do about it (often a command); null when there is nothing to do. */
  fix: string | null;
}
