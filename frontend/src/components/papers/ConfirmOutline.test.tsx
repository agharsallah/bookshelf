import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../lib/api/errors';
import { fakeApi } from '../review/testing/fakeApi';
import { ConfirmOutline } from './ConfirmOutline';

const PATH = 'documents/bert/outline/confirm';

describe('<ConfirmOutline>', () => {
  it('confirms the outline once, then hands over to the page', async () => {
    const { api, calls } = fakeApi({ [`POST ${PATH}`]: () => ({ document: {}, jobs: [] }) });
    const onConfirmed = vi.fn();
    render(<ConfirmOutline slug="bert" api={api} onConfirmed={onConfirmed} />);

    await userEvent.click(screen.getByRole('button', { name: 'These sections are right' }));

    await waitFor(() => expect(onConfirmed).toHaveBeenCalledOnce());
    expect(calls).toEqual([{ method: 'POST', path: PATH, body: undefined }]);
  });

  it('says why it was refused and can be tried again', async () => {
    const refused = new ApiError({ status: 409, code: 'conflict', message: 'Only a document whose outline needs review can be confirmed.' });
    const { api } = fakeApi({ [`POST ${PATH}`]: () => Promise.reject(refused) });
    const onConfirmed = vi.fn();
    render(<ConfirmOutline slug="bert" api={api} onConfirmed={onConfirmed} />);

    await userEvent.click(screen.getByRole('button', { name: 'These sections are right' }));

    expect((await screen.findByRole('alert')).textContent).toMatch(/needs review/);
    expect((screen.getByRole('button') as HTMLButtonElement).disabled).toBe(false);
    expect(onConfirmed).not.toHaveBeenCalled();
  });
});
