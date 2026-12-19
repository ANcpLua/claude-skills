# PostgreSQL operations

Manage Railway PostgreSQL backups, point-in-time recovery (PITR), high availability (HA), PgBouncer pooling, read-only credentials, tunnels, and Remote MCP database tools. Verified against Railway CLI `5.91.0`, `docs.railway.com/databases/postgresql.md`, `docs.railway.com/ai/agent-database-tools.md`, and Railway Changelog `#0321` on 2026-12-19. For MySQL, Redis, or MongoDB, fetch `https://docs.railway.com/databases.md` and engine pages (`databases/mysql.md`, `databases/redis.md`, `databases/mongodb.md`).

All `railway postgres` subcommands accept `--project`, `--environment`, `--service`, and `--json`. Resolve the primary Postgres service ID first when a URL points at a replica or pooler. Config-changing actions deploy immediately unless `--no-deploy` is passed (which stages the change without deploying; it is not a dry-run).

## Connect and read-only credentials

```bash
railway connect postgres --project <p> --environment <e>
railway connect postgres --ssh                           # SSH tunnel without public TCP proxy (auto-used when no proxy exists)
railway connect postgres --tunnel-only --port 15432      # local tunnel for TablePlus/DBeaver/DataGrip/pgAdmin
railway connect postgres --read-only --yes               # adds read-only credential if missing & connects

railway postgres credentials --service <pg> --read-only --yes --json
railway postgres credentials --service <pg> --read-only --reset --yes
```

- `credentials` manages only the read-only credential (`--read-only` required; requires PostgreSQL 14+ on Railway's Postgres image, user `railway_readonly`); primary credentials live in `railway variable list`. Keep output private because both `credentials` and `--tunnel-only` print passwords.
- Enabling read-only credentials injects `READONLY_POSTGRES_USER`, `READONLY_POSTGRES_PASSWORD`, `READONLY_DATABASE_URL` (routes to replicas on HA clusters), and `READONLY_DATABASE_PUBLIC_URL` (when Public Access / public TCP proxy is enabled); reference from read-only services as `DATABASE_URL=${{Postgres.READONLY_DATABASE_URL}}`.
- Creating the read-only credential (`railway connect postgres --read-only --yes` or `railway postgres credentials --service <pg> --read-only --yes`) adds the read-only user without changing primary credentials; rotating it with `railway postgres credentials --service <pg> --read-only --reset --yes` rotates only the read-only password (leaving primary credentials untouched). Both actions restart Postgres (rolling one member at a time on HA clusters). Non-interactive CLI runs pass `--yes` (and `--2fa-code <code>` when 2FA is active).
- Local `psql` is required unless `--tunnel-only` is used.

## Point-in-time recovery (PITR), backups, and schedules

```bash
railway postgres pitr status --service <pg> --json
railway postgres pitr enable --service <pg>
railway postgres pitr disable --service <pg>
railway postgres pitr progress --service <pg> --json     # HA rolling enable/disable workflow; also cancel|clear
railway postgres pitr restore --service <pg> --at 2026-12-18T10:00:00Z --new-service-name postgres-restored

railway postgres pitr backup list --service <pg> --json
railway postgres pitr backup create --service <pg> --name pre-migration
railway postgres pitr backup lock <backup-id> --service <pg>
railway postgres pitr backup restore <backup-id> --service <pg>    # overwrites in place; rejected on HA clusters
railway postgres pitr backup delete <backup-id> --service <pg>
railway postgres pitr schedule list --service <pg> --json
railway postgres pitr schedule set --daily --weekly --service <pg> # --none disables schedules
```

- `pitr restore` creates a **separate** service (does not switch app traffic); pass explicit UTC timestamps (or relative offsets like `30m`) after checking archive bounds in `pitr status`.
- `pitr status` runs a best-effort SSH archive probe; `unavailable` means the probe could not connect, not that backups are disabled.
- PITR and manual/scheduled backups require the Pro plan.

## High availability (HA) and PgBouncer

```bash
railway postgres ha status --service <pg> --json
railway postgres ha convert --service <pg> --replicas 2 --coordinators 3 --edge 1
railway postgres ha scale --service <pg> --replicas 3
railway postgres ha switchover --service <pg> --to <replica-name-or-id>
railway postgres ha revert --service <pg>

railway postgres pgbouncer status --service <pg> --json
railway postgres pgbouncer add --service <pg> --pool-mode transaction   # transaction|session|statement
railway postgres pgbouncer configure --service <pg> --max-client-conn 200
railway postgres pgbouncer scale --service <pg> --replicas 2
railway postgres pgbouncer remove --service <pg>
```

- `--replicas` counts replicas **excluding the primary**. Conversion requires a minor-tagged official image.
- When converting standalone Postgres to HA via MCP, remove PgBouncer first (then re-add it on top of HA).
- `ha revert` protects the acting primary and preserves PgBouncer; pass `--remove-orphans` only after inspecting live config and history, because orphaned nodes lose cluster-ownership metadata.
- Verify `ha status --json` after `convert`, `scale`, or `switchover` to confirm primary leadership and healthy replication.

## Remote MCP Postgres tools (`https://mcp.railway.com`)

Server-checked tools for official Railway Postgres templates (none execute arbitrary SQL):

- **Inspect (read-only, no credentials):** `describe-database`, `get-database-stats`, `audit-database`.
- **Features & backups:** `enable-database-feature` / `disable-database-feature` (HA, PITR, PgBouncer; Railway takes an automatic 21-day pre-change backup before HA/PITR changes), `create`/`list`/`restore`/`delete-service-backup`, `update-service-backup-schedule`, `restore-database-to-time`, `accept-deploy`.
- **Password rotation:** `reset-database-password`, `get-database-password-rotation-progress` (rotates database passwords—supporting both primary and, per Changelog `#0321`, read-only credentials; inspect the live MCP tool schema and select the read-only target explicitly before calling so primary credentials are not rotated unintentionally; OAuth MCP clients do not receive the new password—read it from dashboard variables).
- **Extensions & concurrent indexes:** `list`/`install`/`update`/`uninstall-database-extension`, `list`/`create`/`drop-database-index` (`CONCURRENTLY`, without blocking writes).
- **In-place major version upgrade:** `upgrade-database-major-version` (stops, backs up, upgrades), `get-database-upgrade-status` (kept 30 days), `revert-database-major-upgrade` (restores pre-upgrade backup; discards post-upgrade writes).
- **2FA boundary over MCP:** OAuth MCP tokens cannot carry 2FA codes, so on 2FA-enabled accounts `delete-service-backup` and `accept-deploy` for staged deletions (HA revert, PgBouncer removal, standalone PITR off) are refused and handled in the dashboard.

## Local history and DDL boundary

```bash
railway postgres history --service <pg> --limit 10 --json
```

`history` records **local CLI operations on this machine** only. For query plans, slow queries, or bloat, connect with `railway connect postgres --read-only`; keep cluster-altering DDL (`ALTER SYSTEM SET`, `CREATE/DROP EXTENSION`) with the operator's terminal.
