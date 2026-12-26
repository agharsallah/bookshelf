import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Quality } from '../../lib/api/types/quality';
import { QualityReport } from './QualityReport';

const quality = (over: Partial<Quality> = {}): Quality => ({ writers: [], reports: [], answers_saved: 0, answers_marked: 0, runs: [], ...over });

describe('<QualityReport>', () => {
  it('says how to run the test questions before the first run', () => {
    render(<QualityReport quality={quality()} />);
    expect(screen.getByText('uv run python -m app.evals')).toBeTruthy();
  });

  it('sets runs side by side, leaves out what a run did not measure, and names what was missed', () => {
    const run = (at: string, summary: Record<string, number>, failed: string[] = []) => ({ at, answers: 'facts' in summary, note: '', summary, failed });
    render(<QualityReport quality={quality({ runs: [run('2026-12-24T10:00:00Z', { found: 0.9 }, ['ppo-clip']), run('2026-12-23T10:00:00Z', { found: 0.8, facts: 0.5 })] })} />);
    const rows = within(screen.getByRole('table')).getAllByRole('row');
    expect(rows.map((r) => r.textContent)).toEqual(['Test questions24 December 202623 December 2026', 'Right document in the top 590%80%', 'Expected facts in the answer—50%']);
    expect(screen.getByText(/ppo-clip/)).toBeTruthy();
  });
});
