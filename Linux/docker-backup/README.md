# Automated Docker Backup System (PostgreSQL + Docker volumes)

A dedicated **backup container** that, on a cron schedule, dumps PostgreSQL, archives Docker
volumes, rotates old copies, and **restore-tests** the result, so you know the backups actually work.

    ┌──────────────┐   pg_dump (network)    ┌────────────────────────────┐
    │ db (Postgres)│ ─────────────────────▶ │ backup container           │
    └──────────────┘                        │  cron ─▶ backup-all.sh     │   ./backups/  (your disk)
    ┌──────────────┐   mounted read-only    │          ├ backup-db.sh    │ ─▶ postgres/{daily,weekly,monthly}
    │ appdata vol  │ ─────────────────────▶ │          ├ backup-volumes  │ ─▶ volumes/{daily,weekly,monthly}
    └──────────────┘   /source/appdata      │          └ rotate.sh       │ ─▶ logs/
                                            │  cron ─▶ test-restore.sh   │
                                            └────────────────────────────┘

`writer` is a demo app that keeps inserting rows and writing files, so the backups contain live data.

## Run

    cp .env.example .env        # (already done in this zip), then change the password
    docker compose up --build -d
    docker compose logs -f backup

On start the backup container takes one backup immediately (`RUN_ON_START=true`), then follows the cron schedule.

    docker compose exec backup list-backups.sh

## What each script does (`backup/`)

| Script | Purpose |
|---|---|
| `entrypoint.sh` | Saves env for cron, writes the crontab, runs one backup, starts `crond` |
| `backup-all.sh` | What cron runs: DB backup + volume backups + rotation, with a lock against overlapping runs |
| `backup-db.sh` | `pg_dump -Fc` → `.partial` file → verified with `pg_restore --list` → renamed → SHA-256 checksum |
| `backup-volumes.sh` | One `.tar.gz` per folder under `/source/`, verified and checksummed |
| `rotate.sh` | Keeps N daily / weekly / monthly copies per database and per volume |
| `restore-db.sh` | Restore a dump into a new or the live database (verifies checksum first) |
| `restore-volume.sh` | Extract a volume archive into a directory |
| `test-restore.sh` | Restores the newest backups into a throw-away DB / temp dir and checks them |
| `list-backups.sh` | Shows every backup with its size and the last-success timestamps |
| `common.sh` | Shared settings and helpers (logging, rotation, promotion, checksums) |

## Cron scheduling

Schedules come from `.env` and become the container's crontab:

    BACKUP_SCHEDULE="0 2 * * *"          # minute hour day-of-month month day-of-week
    RESTORE_TEST_SCHEDULE="0 3 * * *"

Cron starts jobs with an *empty* environment, so `entrypoint.sh` saves the settings to
`/etc/backup.env` (safely quoted) and `common.sh` loads it. Check what is installed:

    docker compose exec backup cat /etc/crontabs/root

**Watch cron fire in a demo:** set `BACKUP_SCHEDULE="*/2 * * * *"`, run `docker compose up -d`,
and `docker compose logs -f backup`.

## Backup rotation (daily / weekly / monthly)

Every run writes to `daily/`. A copy is also placed in `weekly/` on Sundays and in `monthly/` on the
1st of the month. Then `rotate.sh` keeps only the newest `KEEP_DAILY` / `KEEP_WEEKLY` / `KEEP_MONTHLY`
files per tier (default 7 / 4 / 6), separately for each database and each volume.

**See rotation happen without waiting weeks** (extra arguments force the promotion):

    # in .env set KEEP_DAILY=3 KEEP_WEEKLY=2, then: docker compose up -d
    for i in 1 2 3 4 5; do docker compose exec backup backup-all.sh weekly monthly; sleep 1; done
    docker compose exec backup list-backups.sh      # only 3 daily, 2 weekly, 2 monthly remain

## Restore testing

    docker compose exec backup test-restore.sh

It restores the latest dump into a temporary database `restore_test_<timestamp>`, compares the table
count with the live database, checks that `customers` has at least `RESTORE_TEST_MIN_ROWS` rows,
extracts the latest volume archives to a temp folder, and then deletes everything. The exit code is
non-zero on failure (and a webhook alert is sent if `NOTIFY_WEBHOOK_URL` is set). It runs daily from cron.

## Disaster recovery drill

    docker compose stop writer                                   # stop new writes
    docker compose exec db psql -U app_user -d appdb -c "DROP TABLE customers;"   # 💥 disaster
    docker compose exec backup restore-db.sh latest --yes        # restore the live DB
    docker compose exec db psql -U app_user -d appdb -c "SELECT count(*) FROM customers;"   # 5 again
    docker compose start writer

Safer: restore into a *new* database first and inspect it:

    docker compose exec backup restore-db.sh latest appdb_check
    docker compose exec db psql -U app_user -d appdb_check -c "SELECT * FROM customers;"

**Restore a volume.** Extract into the `./restore` folder to inspect:

    docker compose exec backup restore-volume.sh latest:appdata /restore/appdata
    ls restore/appdata

Or restore into the real Docker volume (stop whatever uses it first; check the exact volume name with
`docker volume ls`, it is `<folder-name>_appdata`):

    docker compose stop writer
    docker run --rm -v docker-backup_appdata:/target -v "$PWD/backups/volumes/daily":/backup:ro \
      alpine sh -c "rm -rf /target/* && tar -xzf /backup/<archive>.tar.gz -C /target"
    docker compose start writer

## Prove the safety checks work

    # corrupt the newest dump: restore-db.sh and test-restore.sh now refuse it (checksum mismatch)
    echo garbage >> backups/postgres/daily/$(ls backups/postgres/daily | grep dump$ | sort | tail -1)
    docker compose exec backup test-restore.sh ; echo $?        # FAIL, exit code 1

## Design decisions worth understanding

- **Databases are dumped, not copied.** Tarring a *running* PostgreSQL data directory can give an
  inconsistent, unrestorable copy. `pg_dump` takes a consistent snapshot. Plain volumes (uploads, configs)
  are archived with `tar`, read-only mounted so the backup can never damage the source.
- **`.partial` files**: a crash mid-backup never leaves something that looks like a valid backup.
- **Checksums** detect silent corruption before you rely on a file in an emergency.
- **A backup you never restored is only a hope**, hence the automated restore test.
- **Dump format**: custom format (`-Fc`) is compressed and lets `pg_restore` restore selected tables.
- **Version match**: the backup image uses `postgresql16-client` to match the `postgres:16` server.
  If you change the server's major version, change the package in `backup/Dockerfile` too.
- **Healthcheck**: the backup container reports *unhealthy* if no backup succeeded in 26 hours
  (`docker compose ps`).

## Notes

- Files in `./backups` are created by root inside the container. On Linux use `sudo chown -R $USER backups`
  if you want to edit or delete them from the host.
- Backups on the same machine do not protect against disk failure or theft. See below.
- The "demo writer" service is only there to generate data; remove it when you adapt this to a real app,
  and mount your real volumes under `/source/<name>` in the `backup` service.

## Back up your own volumes

Add a line to the `backup` service's `volumes:` (read-only):

    - my_app_uploads:/source/my_app_uploads:ro

Every folder under `/source/` becomes its own archive series with its own rotation. No script changes needed.

## Ideas to extend it

- **Off-site copy (3-2-1 rule)**: sync `./backups` to S3/Backblaze/Google Drive with `rclone` or `aws s3 sync`
- **Encryption**: pipe dumps through `age` or `gpg` before they leave the machine
- **Monitoring**: expose "seconds since last backup" to Prometheus (project 4) via the node-exporter textfile collector
- **Point-in-time recovery**: add WAL archiving (`archive_command`) or use pgBackRest / WAL-G
- Back up several databases by looping `backup-db.sh` over a list
