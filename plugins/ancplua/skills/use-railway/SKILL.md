---
name: use-railway
description: "Use when a task involves Railway: the railway CLI, railway.com, a *.up.railway.app service, .railway/railway.ts IaC, or a Railway project, service, Website, Function, cron job, deployment, Docker/GHCR image, Postgres database (PITR, HA, PgBouncer, read-only credentials), persistent volume, bucket, domain, private network, Edge Rule, environment, variable, template, RailQL query (railway o11y), Railway OpenTelemetry trace, usage limit, or Railway changelog. Covers provisioning, configuring, deploying, troubleshooting, inspecting logs/metrics/traces/files, and tearing down Railway resources. Not for OpenTelemetry outside Railway, non-Railway MCP servers, or deployments on other platforms."
allowed-tools: Bash(railway:*), Bash(which:*), Bash(command:*), Bash(curl:*)
---

# Use Railway

Snapshot checked on 2026-12-19 against Railway CLI `5.91.2` and `docs.railway.com/llms.txt` (`*.md`), incorporating a 7-service `.NET 11` + `Bun` + `Docker` + `Postgres` live Railway trial (2026-12-18). Tailored to `.NET 11 NativeAOT`, `Bun`, `Docker/GHCR`, `Postgres`, Railway templates, `RailQL`, and billing limits; for anything outside these references (other database engines, sandboxes, cloud agents, feature flags, other SDK languages), fetch `https://docs.railway.com/llms.txt` and read `<path>.md` directly.

## Context and interface choice

Railway hierarchy: **Workspace** → **Project** → **Environment** (`production`, `staging`, …) → compute primitives (**Service**, **Website**, **Cron Job**, **Function**) and **Bucket**.

- **URL IDs win over local links.** From `https://railway.com/project/<PROJECT_ID>/service/<SERVICE_ID>?environmentId=<ENV_ID>`, pass `--project`, `--environment`, and `--service` directly instead of mutating local directory state with `railway link`. Without `environmentId`, resolve it with `railway environment list --project <PROJECT_ID> --json`.
- **Unlinked discovery:** `railway whoami --json` (workspaces), `railway project list --json`, `railway status --json`, `railway service list --project <p> --environment <e> --json`.
- **Choose the interface (CLI-first):**
  - **CLI (`railway 5.91+`, default locally):** deploys (`railway up`), file transfers (`service files`, `volume files`), `railway o11y` RailQL queries, `railway connect`/`ssh`/`run`, `.railway/railway.ts` IaC, Postgres ops, templates, usage limits, teardown. Pass `--json` on CLI commands (`railway api` emits JSON by default and has no `--json` flag).
  - **Remote MCP (`https://mcp.railway.com`, OAuth — on-demand only):** skip `railway mcp install` globally so ~35+ narrow tool schemas do not sit in every session; reach for Remote MCP in hosted/web chats with no CLI or for MCP-only tasks (Observability dashboard blocks, project webhooks, Postgres major-version upgrades).
  - **GraphQL (`railway api`):** operations without a CLI/MCP equivalent (project/service rename, PR deploys, environment-targeted `templateDeployV2`); inspect live types first with `railway api search` and `railway api describe`.
- **CLI and plugin ownership:** upgrade `railway` via the owning package manager (`mise` or Homebrew) rather than `railway upgrade`. Skip `railway skills`, `railway setup agent`, and installing upstream `railwayapp/railway-skills` when skills come from a managed plugin marketplace or symlinked repo so symlinked skill folders are not collided with or bloated.

## Live-proven gotchas (2026-12-18 live trial; CLI flags checked against `railway 5.91.2` on 2026-12-19)

1. **`railway add --json`:** without `--json`, provisioning prints nothing and looks stalled; check `railway service list --json` before retrying to avoid duplicate services.
2. **`railway up` is async and `.gitignore`-aware:** `--detach` (and non-TTY `up` without `--ci`/`--json`) returns at `QUEUED` after upload, not when live—poll `railway deployment list --json` until `SUCCESS`/`FAILED`/`CRASHED` (report `NEEDS_APPROVAL`, `SKIPPED`, or `SLEEPING` verbatim). `railway up` respects `.gitignore`, so local artifacts matched by `.gitignore` (such as `*.nupkg`) are excluded unless un-ignored.
3. **IPv6 private networking (`::`):** Railway's `*.railway.internal` mesh routes over IPv6. Services bound only to `0.0.0.0` miss sibling traffic—bind dual-stack (`::` / `http://[::]:8080`). For YAML-parsed configs such as Elasticsearch, quote IPv6 in JSON array form (`http.host=["0.0.0.0","::"]`) because bare `::` fails YAML parsing.
4. **Volumes + non-root containers + single-writer locks:** Railway mounts persistent volumes owned by `root:root`. Chiseled/non-root images (`USER app`, UID `1654`) need `RAILWAY_RUN_UID=0` to write cleanly without manual `chown`. Single-writer file databases (DuckDB, SQLite) need `deploy.overlapSeconds: 0` and `drainingSeconds: 60` so redeploys stop the old replica before starting the replacement against the same volume.
5. **Template `${{secret(32)}}` inside JSON values:** Railway resolves `${{SERVICE_VAR}}` references cleanly inside JSON-formatted variables (e.g., `NAMI_OTLP_PROJECT_KEYS` referencing flat `${{NAMI_INGEST_KEY}}` and `${{NAMI_READ_KEY}}`), letting sibling services consume `${{nami.NAMI_INGEST_KEY}}` directly without JSON escaping.
6. **CLI `5.91.2` subcommand flag placement and non-interactive edits:**
   - `railway volume --service <svc> add --mount-path /data --json` (`--service` goes **before** `add`, not after).
   - `railway volume --project <p> --environment <e> files --volume <id> list / --json` (`--volume` goes **before** `list`/`download`/`upload`/`delete`).
   - `railway environment edit --service-config ...` prompts interactively (`Apply changes now? (Y/n)`), whereas piping a JSON patch on stdin (`railway environment edit --project <p> --environment <e> --json < patch.json`) commits non-interactively.
   - `railway delete --project <id> --yes --json` soft-deletes projects for 48 hours (`deletedAt` populated while endpoints return `404` immediately); filter `deletedAt == null` when verifying active projects in `railway project list --json`.
7. **RailQL replaces deprecated log filter syntax:** prefer `railway o11y query` (CLI `5.78+`; requires user/workspace token—not project `RAILWAY_TOKEN`—and filters service inside `{service=...}` rather than `--service`) or MCP `railql-query`.

## Safety boundaries

- **Protect secrets:** `variable list --json`/`--kv`, `postgres credentials`, `bucket credentials`, and `connect --tunnel-only` print plaintext secrets—keep values out of logs and reports. In `variable list`, `null` (JSON) or `<sealed>` (table) means a write-only sealed variable already exists; leave it intact unless intentionally rotating.
- **Confirm destructive scope:** `service delete`, `environment delete`, `bucket delete`, `volume delete`, `config apply --confirm-destructive`, and in-place `backup restore` cannot be undone (project `delete` soft-deletes for 48 hours while endpoints return `404` immediately); verify exact IDs before passing `--yes`.
- **Keep cluster-wide Postgres DDL with the operator:** show exact `ALTER SYSTEM SET` / `CREATE EXTENSION` / `DROP EXTENSION` commands and restart impact for the operator's terminal rather than running them directly.

## Quick command map

```bash
# Discovery & provisioning
railway whoami --json
railway project list --json
railway service list --project <p> --environment <e> --json
railway init --name <project> --workspace <workspace> --json
railway add --service <name> --json
railway add --database postgres --json
railway volume --service <svc> add --mount-path /data --json
railway domain --service <svc> --port 5100 --json

# Variables & deploy
printf "%s" "$SECRET" | railway variable set KEY --stdin --service <svc> --skip-deploys
railway up --detach --json --project <p> --environment <e> --service <svc> -m "<summary>"
railway up --website --service <svc> --environment <e> --detach --json
railway deployment list --project <p> --environment <e> --service <svc> --limit 10 --json
railway restart --project <p> --environment <e> --service <svc> --yes
railway redeploy --project <p> --environment <e> --service <svc> --yes

# RailQL observability, logs, files, Postgres, usage, changelog, teardown
railway o11y schema --project <p> --environment <e> --json
railway o11y query 'logs{service=api level=error}' --project <p> --environment <e> --since 1h --json
railway logs --project <p> --environment <e> --service <svc> --lines 200 --json
railway volume --project <p> --environment <e> files --volume <vol> list / --json
railway service files list /app --service <svc> --json
railway connect postgres --read-only --yes
railway usage --workspace <ws> --json
railway changelog search <query> --json
railway delete --project <p> --yes --json
```

## Reference routing

| Task | Reference | Covers |
| --- | --- | --- |
| Provision services, volumes, buckets, functions, cron, networking, webhooks | [setup-and-configure.md](references/setup-and-configure.md) | `init`, `add`, `volume` + `volume files`, `service files`, buckets, Bun functions, cron, environments, variables, stdin JSON `environment edit`, domains, IPv6 private network, TCP proxies, outbound static IP/IPv6, CDN, WAF, Edge Rules, MCP webhooks |
| Deploy containers/websites, tune builds, inspect logs/metrics, SSH, triage | [deploy-and-operate.md](references/deploy-and-operate.md) | `up --detach`/`--ci`/`--website` (`_redirects`/`_headers`/`vercel.json`), polling, `redeploy`/`restart`/`down`, Railpack/Dockerfile/monorepo, `logs`, `metrics`, `ssh` + keys, failure triage |
| Query logs, metrics, HTTP, flows, DNS, or traces with RailQL | [railql.md](references/railql.md) | `railway o11y schema|check|query` and MCP `railql-*`, sources, filters, rollups, stages, legacy-tool translation, Observability dashboard panels, diagnostics |
| Manage PostgreSQL (CLI & Remote MCP) | [postgres.md](references/postgres.md) | `pitr`, `ha`, `pgbouncer`, `credentials --read-only`, `connect postgres`, Remote MCP tools (audit, extensions, concurrent indexes, major-version upgrade/revert, 2FA boundary), `history` |
| Set up or inspect OpenTelemetry tracing (`.NET` / `Bun`) | [tracing.md](references/tracing.md) | Per-env `railway trace` / MCP `get-tracing`/`set-service-tracing`/`get-tracing-coverage`, SDK-only status (eBPF off), injected `OTEL_*` vars, `.NET 11` & Bun Functions, IaC `tracing` gate, sampling, reading traces |
| Author `.railway/railway.ts` Infrastructure as Code | [iac.md](references/iac.md) | `.railway/railway.ts` DSL helpers, `config init|pull|plan|apply|partials`, saved CI plans, `tracing` SDK gate |
| Inspect billing usage and spending limits | [usage.md](references/usage.md) | `railway usage`, `usage projects`, `usage limit` (`workspace` compute vs `agent` caps) |
| Query GraphQL API, templates, changelog, docs, or Central Station | [api-and-docs.md](references/api-and-docs.md) | `docs.railway.com/llms.txt` & `*.md`, `railway changelog` / MCP changelog, `railway api`, templates (`${{secret()}}`, Private Docker Images, Metrics/Kickbacks, OSS Partners, `templateDeployV2`), Central Station |
