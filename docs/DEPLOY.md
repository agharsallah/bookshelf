# The private deployment

https://bookshelf.ionloft.com runs on the Contabo server, behind a login that covers every page and the API. The server
side lives in the `vps-contabo` repo (role `bookshelf`, runbook `docs/runbooks/bookshelf.md`); run there, in `ansible/`:

```sh
make bookshelf-deploy   # this checkout as it is: web build, database dump, pending migrations, restart
make bookshelf-data     # library/, .media/ and .audio/
```

- **Database**: the `bookshelf` database that `backend/.env` points at (`PGHOST`). `scripts/dev.sh` uses only that one,
  so your computer and the site show the same library. The old local copy in `.pgdata/` is only for tests. The site signs in as `bookshelf_app`, which cannot change the schema.
- **Jobs**: the server has no Claude or Cursor sign-in. It runs every job that needs none; the others wait in the
  queue until the app on your computer runs against the same database.
- **Adding papers**: works on the site and on your computer. The server fetches, parses and indexes them
  (`worker --model-free`, `app/jobs/model_free.py`); the summaries and explanations wait for your computer's app. With
  `BOOKSHELF_FILES_REMOTE` in `backend/.env` that app fetches the files it lacks from the server and sends it new originals,
  and with `BOOKSHELF_API_WORKER_MODELS_ONLY=true` it leaves the server's kinds to the server.
- **Search**: the server has its own Qdrant, filled from Postgres by its worker. `scripts/dev.sh`
  reaches the same index through SSH (`BOOKSHELF_QDRANT_TUNNEL` in `backend/.env`).
- **Discover**: the daily digest is made by the app on your computer while it runs, and shows on the site at once.
- **Speed**: nginx sends the web build's files itself, and the API and the web app go ahead of the server's background
  jobs (`bookshelf_public`'s `static`, `bookshelf_cpu_weight` in the role).
- **Web build**: `SITE_HOST=<host> pnpm build` (`frontend/astro.config.mjs`) trusts the HTTPS proxy for that host and
  bundles the dependencies, so `dist/` runs with Node.js alone.
