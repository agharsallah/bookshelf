import { render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { fakeApi } from '../review/testing/fakeApi';
import { DatabaseAdmin } from './DatabaseAdmin';
import { dbStatus, settingsOf, snapshotStatus } from './testing';

const setup = (database_admin: boolean) => {
  const { api, calls } = fakeApi({
    'GET settings': () => settingsOf({ database_admin }),
    'GET database': () => dbStatus(),
    'GET database/snapshot': () => snapshotStatus(),
  });
  render(<DatabaseAdmin api={api} />);
  return calls;
};

describe('<DatabaseAdmin>', () => {
  it('shows the databases and the snapshot where the server manages them', async () => {
    setup(true);
    expect(await screen.findByText('This computer')).toBeTruthy();
  });

  it('asks nothing of a server that does not', async () => {
    const calls = setup(false);
    await waitFor(() => expect(calls.map((c) => c.path)).toEqual(['settings']));
    expect(screen.queryByRole('heading')).toBeNull();
  });
});
