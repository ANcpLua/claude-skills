# Database operations

Manage Postgres, MySQL, Redis, and MongoDB recovery, high availability, pooling, read-only credentials, and client tunnels. Checked against Railway CLI `5.91.0` on 2026-12-18.

## Engine capabilities

| Engine | CLI tree | Capabilities |
| --- | --- | --- |
| **Postgres** | `railway postgres` | `pitr`, `ha`, `pgbouncer`, `credentials --read-only`, `history` |
| **MySQL** | `railway mysql` | `ha`, `pitr`, `credentials --read-only` (`5.91.0+`), `history` |
| **Redis** | `railway redis` | `ha`, `history` |
| **MongoDB** | `railway mongo` | `ha`, `history` |

All four trees accept `--project`, `--environment`, `--service`, and `--json`. Resolve the primary database service ID first when a URL points at a replica or pooler. Config-changing actions deploy immediately unless `--no-deploy` is passed (which stages the config change without deploying; it is not a dry-run). Image eligibility depends on Railway's engine templates.

## Connect and read-only credentials (`5.91.0+`)

```bash
railway connect <db-service> --project <proj> --environment <env>
railway connect <db-service> --ssh                           # SSH tunnel without public TCP proxy (auto-used when no proxy exists)
railway connect <db-service> --tunnel-only --port 15432      # holds local tunnel open for TablePlus/DBeaver/pgAdmin
railway connect <db-service> --read-only --yes               # Postgres & MySQL (5.91.0+); adds read-only credential if missing & opens tunnel

railway postgres credentials --service <pg> --read-only --yes --json
railway postgres credentials --service <pg> --read-only --reset --yes
railway mysql credentials --service <mysql> --read-only --yes --json
railway mysql credentials --service <mysql> --read-only --reset --yes
```

- `credentials` manages the read-only credential (`--read-only` required); primary credentials live in `railway variable list`. Avoid echoing output from `credentials` or `--tunnel-only` because both print passwords.
- **Restart behavior difference (verified in CLI `5.91.0`):**
  - **Postgres:** adding or `--reset`ting the read-only credential restarts the database (rolling one member at a time on HA clusters).
  - **MySQL (`5.91.0+`):** adding or `--reset`ting creates/rotates the user while MySQL keeps running (no database restart); `--reset` redeploys services referencing the credential. Read-only MySQL has no public URL, so external access uses `railway connect mysql --read-only`.
- Non-interactive runs pass `--yes` (and `--2fa-code <code>` when 2FA is active). Local client binaries (`psql`, `mysql`, `redis-cli`, `mongosh`) are required unless `--tunnel-only` is used.

## Point-in-time recovery (Postgres and MySQL)

```bash
railway postgres pitr status --service <pg> --json
railway postgres pitr enable --service <pg>
railway postgres pitr disable --service <pg>
railway postgres pitr progress --service <pg> --json         # HA rolling enable/disable workflow; also cancel|clear
railway postgres pitr restore --service <pg> --at 2026-12-18T10:00:00Z --new-service-name postgres-restored

railway mysql pitr enable --service <mysql>
railway mysql pitr restore --service <mysql> --at 2026-12-18T10:00:00Z
```

- `pitr restore` creates a **separate** service (it does not switch app traffic); prefer explicit UTC timestamps (relative offsets like `30m` also work) after checking coverage in `pitr status`.
- `pitr status` runs a best-effort SSH archive probe; `unavailable` means the probe could not connect, not that backups are off.
- **Postgres backups & schedules:**
  ```bash
  railway postgres pitr backup list --service <pg> --json
  railway postgres pitr backup create --service <pg> --name pre-migration
  railway postgres pitr backup lock <backup-id> --service <pg>
  railway postgres pitr backup restore <backup-id> --service <pg>            # overwrites in place; rejected on HA clusters
  railway postgres pitr backup delete <backup-id> --service <pg>
  railway postgres pitr schedule list --service <pg> --json
  railway postgres pitr schedule set --daily --weekly --service <pg>         # --none disables schedules
  ```

## High availability (Postgres, MySQL, Redis, MongoDB)

```bash
railway postgres ha status --service <pg> --json
railway postgres ha convert --service <pg> --replicas 2 --coordinators 3 --edge 1
railway postgres ha scale --service <pg> --replicas 3
railway postgres ha switchover --service <pg> --to <replica-name-or-id>
railway postgres ha revert --service <pg>

railway mysql ha convert --service <mysql> --replicas 2      # MySQL, Redis, MongoDB: odd total voting nodes >= 3 -> even --replicas (2, 4, ...)
railway redis ha convert --service <redis> --replicas 2
railway mongo ha convert --service <mongo> --replicas 2
```

- `--replicas` counts replicas **excluding the primary**. MySQL, Redis, and MongoDB elect primaries among data nodes, so total nodes need to be odd (≥3) → pass an even `--replicas` (`2`, `4`, …). Conversions also require a minor-tagged source image (e.g., `redis:8.2`).
- After `convert`, `scale`, or `switchover`, reread `ha status --json` to confirm primary role and healthy replication; config commit alone does not confirm sync.
- `ha revert` returns the database to standalone while protecting the acting primary (and preserving Postgres's PgBouncer pooler). Pass `--remove-orphans` only after inspecting live config and history, because orphaned nodes can lose cluster-ownership metadata.

## Postgres PgBouncer pooling

```bash
railway postgres pgbouncer status --service <pg> --json
railway postgres pgbouncer add --service <pg> --pool-mode transaction        # transaction|session|statement
railway postgres pgbouncer configure --service <pg> --max-client-conn 200
railway postgres pgbouncer scale --service <pg> --replicas 2
railway postgres pgbouncer remove --service <pg>
```

Verify the pooler deployment and endpoint before switching app connection strings, and restore a direct path before removing the pooler. When converting a standalone Postgres service to HA via MCP, remove PgBouncer first (then re-add it on top of HA).

## Remote MCP database tools

Remote MCP (`https://mcp.railway.com`, `docs.railway.com/ai/agent-database-tools.md`) exposes server-checked database tools for official Railway database templates (none execute arbitrary SQL):

- **Inspect (read-only, no credentials):** `describe-database`, `get-database-stats`, `audit-database`.
- **Features & backups:** `enable-database-feature` / `disable-database-feature` (HA, PITR, PgBouncer; Railway takes a 21-day pre-change backup before HA/PITR changes), `create`/`list`/`restore`/`delete-service-backup`, `update-service-backup-schedule`, `restore-database-to-time`, `accept-deploy`.
- **Password rotation:** `reset-database-password`, `get-database-password-rotation-progress` (OAuth MCP clients do not receive the new password—read it from dashboard variables).
- **Postgres extensions & concurrent indexes:** `list`/`install`/`update`/`uninstall-database-extension`, `list`/`create`/`drop-database-index` (`CONCURRENTLY`, without blocking writes).
- **Postgres major version upgrades:** `upgrade-database-major-version` (stops, backs up, upgrades in place), `get-database-upgrade-status` (kept 30 days), `revert-database-major-upgrade` (restores pre-upgrade backup; discards post-upgrade writes).
- **2FA boundary over MCP:** OAuth MCP tokens cannot carry 2FA codes, so on 2FA-enabled accounts `delete-service-backup` and `accept-deploy` for staged deletions (HA revert, PgBouncer removal, standalone PITR off) are refused and handled in the dashboard instead.

## Local history and engine inspection

```bash
railway postgres history --service <pg> --limit 10 --json    # also mysql|redis|mongo history
```

`history` records **local CLI operations on this machine** only—pair it with fresh `status`, `deployment list`, and logs rather than assuming no remote changes occurred. For query plans, slow queries, bloat, or index inspection, connect with `railway connect <db> --read-only` and query the engine's own statistics views; keep server-altering DDL (`ALTER SYSTEM SET`, `CREATE/DROP EXTENSION`) with the operator's terminal.
