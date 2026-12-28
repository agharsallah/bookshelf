/**
 * The database's two sections, where this server lets you manage it. A public server does
 * not (`GET /settings`: `database_admin`): asking it anyway would only show an error. If
 * the settings themselves cannot be read, the sections show and say what is wrong.
 */
import { useEffect, useState } from 'react';
import { browserApi, type ApiClient } from '../../lib/api/client';
import type { SettingsPublic } from '../../lib/api/types/settings';
import { DatabaseSection } from './DatabaseSection';
import { SnapshotSection } from './SnapshotSection';

export function DatabaseAdmin({ api = browserApi }: { api?: ApiClient }) {
  const [offered, setOffered] = useState(false);

  useEffect(() => {
    api.get<SettingsPublic>('settings').then(
      (settings) => setOffered(settings.database_admin),
      () => setOffered(true),
    );
  }, [api]);

  if (!offered) return null;
  return (
    <>
      <DatabaseSection api={api} />
      <SnapshotSection api={api} />
    </>
  );
}
