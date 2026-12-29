import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../lib/api/errors';
import { AiSteps } from './AiSteps';

const answering = (as_is: boolean, jobs: number) => ({
  post: vi.fn().mockResolvedValue({ document: { slug: 'c4', as_is }, jobs: Array.from({ length: jobs }, () => ({})) }),
});

describe('<AiSteps>', () => {
  it('starts the whole pipeline and then offers nothing more', async () => {
    const api = answering(false, 12);
    render(<AiSteps slug="c4" api={api} />);
    await userEvent.click(screen.getByRole('button', { name: 'Run every step' }));

    expect(api.post).toHaveBeenCalledWith('documents/c4/ai', { step: 'everything' });
    expect((await screen.findByRole('heading')).textContent).toBe('The AI steps have started');
    expect(screen.getByRole('status').textContent).toContain('12 jobs are queued');
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('runs one step and keeps the others on offer', async () => {
    const api = answering(true, 1);
    render(<AiSteps slug="c4" api={api} />);
    await userEvent.click(screen.getByRole('button', { name: 'Summarize the chapters' }));

    expect(api.post).toHaveBeenCalledWith('documents/c4/ai', { step: 'summaries' });
    expect(await screen.findByText(/1 job is queued/)).toBeTruthy();
    expect(screen.getAllByRole('button')).toHaveLength(3);
  });

  it('offers a paper no summaries, and an unparsed document only the whole run', () => {
    const { rerender } = render(<AiSteps slug="bert" paper />);
    expect(screen.queryByRole('button', { name: 'Summarize the chapters' })).toBeNull();
    rerender(<AiSteps slug="bert" parsed={false} />);
    expect(screen.getAllByRole('button').map((b) => b.textContent)).toEqual(['Run every step']);
  });

  it('says why it did not start', async () => {
    const api = { post: vi.fn().mockRejectedValue(new ApiError({ status: 409, code: 'conflict', message: 'Already running.' })) };
    render(<AiSteps slug="c4" api={api} />);
    await userEvent.click(screen.getByRole('button', { name: 'Run every step' }));
    expect((await screen.findByRole('alert')).textContent).toContain('Already running.');
  });
});
