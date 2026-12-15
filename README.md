# petrodb

API to PostgreSQL based petrological database

## Run

Copy `.env.sample` to `.env` and modify.

There are two compose files:

| File | Use | How the API is reached |
|---|---|---|
| `docker-compose.local.yml` | local development | `http://localhost:8000` (Postgres on `localhost:5432`) |
| `docker-compose.yml` | production, behind Traefik | `https://$PETROAPI_HOST`, no host ports |

### Local

```
docker compose -f docker-compose.local.yml up -d petrodb        # just the database, for `uv run uvicorn`
docker compose -f docker-compose.local.yml up -d --build        # or the whole stack
```

Both ports are bound to `127.0.0.1` only. Add `-f docker-compose.local.yml`
to the `docker compose exec` commands further below when running locally.

### Production (behind Traefik)

`docker-compose.yml` expects the shared Traefik stack from
`../traefik-optimal` to be running on the same host. That stack creates the
external `reverse-proxy` network, terminates TLS with Let's Encrypt, and
provides the `secure-headers`, `compress` and `rate-limit` middlewares used
here.

1. Point a DNS A/AAAA record for the API hostname at the server.
2. Set `PETROAPI_HOST` in `.env` (required). If the Traefik network isn't
   named `reverse-proxy`, also set `PROXY_NETWORK`.
3. `docker compose up -d --build`

Only `petroapi` joins the proxy network. The database and backup service sit
on an internal network with no host ports and no outbound access. uvicorn is
told to trust `X-Forwarded-*` headers (`FORWARDED_ALLOW_IPS=*`), which is
safe because the API is reachable only through Traefik.

## Create venv
```
uv sync
```

## Tests
```
uv run pytest
```
The tests start their own PostgreSQL container, so Docker must be running. They
do not touch your `.env` database.

## Database Migrations

Schema changes are managed with [Alembic](https://alembic.sqlalchemy.org/) —
the database connection is read from the same `.env`-backed settings the app
uses (`petroapi.settings.get_settings`), not from `alembic.ini`.

Apply all pending migrations (required before first run, and after pulling
any change that touches `src/petroapi/models.py`):
```
uv run alembic upgrade head
```

After changing `src/petroapi/models.py`, generate a migration for the diff
and review the generated file before committing it:
```
uv run alembic revision --autogenerate -m "describe the change"
```

Other useful commands:
```
uv run alembic current    # show the DB's current revision
uv run alembic history    # list all revisions
uv run alembic downgrade -1   # roll back one revision
```

The Docker image runs `alembic upgrade head` automatically on container
start (see `entrypoint.sh`), so no manual step is needed when running via
`docker-compose.yml`.

## Roles and accounts
Each project member has a role: a `viewer` reads, an `editor` also changes data,
and an `owner` also renames or deletes the project and manages its members. New
members are viewers unless a role is given. Users change their own password and
email (`/api/user/me`); the administrator resets passwords and deactivates
accounts.

## Data model

```
project ─┬─ sample ─┬─ grain        textural position: matrix, inclusion, corona, ...
         │          ├─ profile      a traverse
         │          └─ analysis     spot, profile point or bulk analysis
         ├─ analytical session ─ channel   unit, detection limit, method, standard
         ├─ import                  the file analyses were read from
         └─ file                    BSE image, X-ray map, photomicrograph, scan, report
```

An analysis keeps measured numbers in `values` and everything about them in fields of its own: `mineral`, `grain_id`,
`profile_id`/`point_index`/`distance`, stage coordinates `x`, `y`, `z` (µm), `session_id`, `import_id`, `point_no`,
`analysed_at`, `quality` (`ok`, `suspect`, `rejected`), `comment`, `uncertainties` (absolute 1σ), `below_dl`
(column → limit), `correlations` (between isotope ratios), `reported_total`, `overrides` (units, limits and methods that
differ from the session's) and `extra`. Nothing calculated from the measurements is stored.

Every record from a project down notes when and by whom it was made.

The `analyses` table is partitioned by sample, so deleting a sample drops its analyses as a whole. A query over a
project locks every partition it reads; both compose files therefore start PostgreSQL with
`max_locks_per_transaction=256`. Do the same on a server of your own.

## Reading and writing analyses

All routes are under `/api/v2`.

- `GET /api/v2/analyses/{project_id}` filters by `sample_id`, `kind`, `mineral`, `label`, `setting`, `grain_id`,
  `profile_id`, `session_id`, `quality` and by value (`where=SiO2:gt:45`, repeatable). It returns
  `{"items", "sessions", "next"}`; pass `next` as `after` for the following page.
- `POST /api/v2/analyses/{project_id}/{sample_id}` takes a list. Existing records are rejected unless
  `?on_conflict=skip` or `overwrite` is given; overwriting `values` without sending uncertainties, limits or overrides
  clears them.
- `GET`, `PATCH` and `DELETE /api/v2/analysis/{project_id}/{sample_id}/{analysis_id}` work on one.

## Images and maps

`POST /api/v2/file/{project_id}` takes a multipart upload with `kind` (`bse`, `xray_map`, `photomicrograph`, `scan`,
`report`) and optionally `sample_id`, `session_id`, `element`, `comment` and a georeference: `pixel_size_um`, the stage
position `origin_x_um`, `origin_y_um` of the top-left pixel and `rotation_deg`, anticlockwise. With the stage
coordinates of the analyses this places them on the image. `GET /api/v2/files/{project_id}` lists,
`GET /api/v2/file/{project_id}/{file_id}/content` downloads.

The database holds the description; the bytes are in `./files` (`FILES_DIR`), stored under their SHA-256, at most
`MAX_FILE_MB` (512) each. **Create the directory before the first start**, so that Docker does not create it as root:
```
mkdir -p files && sudo chown 1000:1000 files
```
Deleting a record keeps the bytes. `docker compose exec petroapi python -m petroapi.files_gc` removes those that no
record names; older dumps may still name them, so keep `dumps/files`.

## Minerals

Minerals are stored as IMA symbols (Warr 2021): a name, symbol or THERMOCALC/MAGEMin code is accepted (`garnet`, `grt`
and `g` become `Grt`). A symbol typed in its exact case wins (`Sp` is sphalerite, `sp` spinel). An unknown name is
rejected with `422` and suggestions, unless `?allow_custom_mineral=true` is given; typos are never corrected by the
server. The names come from a copy of `petropandas.ima`; update it with `uv run python scripts/sync_ima.py`, never by
hand.

## Roles and accounts
Each project member has a role: a `viewer` reads, an `editor` also changes data, and an `owner` also renames or deletes
the project and manages its members. New members are viewers unless a role is given. Users change their own password and
email (`/api/v2/user/me`); the administrator resets passwords and deactivates accounts.

## Upgrading to the analyses table

This replaces spots, bulk analyses and profile spots, and every `/api` route moves to `/api/v2`, so clients have to be
updated with the server. Take a dump first (see "Backups"). See what the stored mineral names will become, then
upgrade:
```
docker compose exec petrodb-backup su-exec backup /usr/local/bin/backup.sh
mkdir -p files && sudo chown 1000:1000 files
docker compose build
docker compose run --rm --no-deps --entrypoint python petroapi -m petroapi.mineral_report
docker compose up -d
```
Comments, point numbers, totals and textural positions move from the measured values into their fields. Each textural
position becomes one placeholder grain per sample and mineral, which is not a single grain. Nothing is deleted: the old
tables stay as `legacy_spots`, `legacy_bulks` and `legacy_profilespots`, and each analysis names its origin in
`extra.legacy`. `uv run alembic downgrade` goes back only while no analysis has been added since; after that, restore the
dump.

## Run API
```
uv run uvicorn petroapi:app --reload
```

## API Docs

http://localhost:8000/docs (local), `https://$PETROAPI_HOST/docs` (production)

## Backups

`docker-compose.yml` runs a `petrodb-backup` service alongside the database.
It's a cron job (default: daily at 03:00, via `BACKUP_SCHEDULE`) that
`pg_dump`s the database and keeps the dumps in four retention tiers under
the bind-mounted `./dumps` directory:

```
dumps/
  recent/      # every daily dump - kept BACKUP_KEEP_RECENT_DAYS days (default 7)
  last_week/   # Sunday's dump    - kept BACKUP_KEEP_WEEKS weeks     (default 5)
  last_month/  # 1st-of-month dump - kept BACKUP_KEEP_MONTHS months  (default 12)
  last_year/   # Jan 1st dump      - kept BACKUP_KEEP_YEARS years    (default 5)
```

A dump promoted into a tier is hardlinked (not copied) from `recent/`, so it
costs no extra disk space. Uploaded files are copied to `dumps/files/` as they
appear and are never pruned; to restore them, copy that directory back to
`./files`. All four retention windows and the cron schedule
can be overridden via `.env` (`BACKUP_SCHEDULE`, `BACKUP_KEEP_RECENT_DAYS`,
`BACKUP_KEEP_WEEKS`, `BACKUP_KEEP_MONTHS`, `BACKUP_KEEP_YEARS`).

Trigger a backup immediately, without waiting for the schedule:
```
docker compose exec petrodb-backup su-exec backup /usr/local/bin/backup.sh
```

Restore a dump into the running database (interactive - prompts for
confirmation, since it drops everything in the database first):
```
docker compose exec -it petrodb-backup /usr/local/bin/restore.sh /dumps/recent/<file>.dump
```
Run it with no argument to list the available dumps.

### Bootstrapping a new deployment from an existing backup

If `./dumps/` already has a dump when `petrodb` starts against a
**fresh, empty** data directory (e.g. first deploy on a new host, or after
emptying `./postgres-data`), it restores the newest dump across all tiers
(`recent`, `last_week`, `last_month`, `last_year`, ordered by the timestamp in
the filename) automatically before the database comes up
(`backup/restore-on-init.sh`, wired in via the official Postgres image's
`docker-entrypoint-initdb.d` mechanism). This only ever runs on that
first-time initialization — an existing, already-initialized `postgres-data`
volume is never touched by it, so it's safe to leave in place permanently.
If no backup exists yet, the database just starts empty as before.

Options (set in `.env`):

- `RESTORE_DUMP` — restore a specific dump instead of the newest, as a path
  relative to `./dumps` (e.g. `last_month/petrodb_20260101_030000.dump`).
- `RESTORE_ON_INIT=false` — skip the restore and start with an empty database.

The restore runs in a single transaction (`--single-transaction
--exit-on-error`), so it either fully succeeds or leaves nothing behind. If it
fails, a `RESTORE_FAILED` marker is written into the data directory: the
`petrodb` healthcheck then stays unhealthy, so `petroapi` and `petrodb-backup`
never start against an empty database (which would otherwise start
overwriting/pruning your good dumps). To recover, fix the cause (or point
`RESTORE_DUMP` at another dump), then:
```
docker compose down
rm -rf ./postgres-data/*
docker compose up -d
```

Backups currently reuse the app's own database role (`DBUSER`/`DBPASSWORD`);
a dedicated read-only role for the backup job would be a reasonable future
hardening step.
