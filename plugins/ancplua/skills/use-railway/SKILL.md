---
name: use-railway
description: "Use when a task involves Railway: the railway CLI, railway.com, a *.up.railway.app service, .railway/railway.ts/.py/.go IaC (or legacy railway.json/railway.toml), or a project, service, deployment, database (Postgres, MySQL, Redis, MongoDB), bucket, volume, function, cron, sandbox, cloud agent, domain, private network, environment, variable, RailQL query (railway o11y), Railway OpenTelemetry trace, feature flag, usage limit, or Railway changelog. Covers creating, configuring, deploying, troubleshooting, inspecting files/logs/metrics/traces, database PITR/HA/pooling/read-only credentials, and tearing down Railway resources. Not for OpenTelemetry outside Railway, MCP servers, or deployments on other platforms."
allowed-tools: Bash(railway:*), Bash(which:*), Bash(command:*), Bash(curl:*)
---

# Use Railway

Snapshot checked on 2026-12-18 against live Railway CLI `5.91.0`, `railwayapp/railway-skills` (`a4064f2`), and `docs.railway.com/llms.txt` (`*.md`).

## Resource model and context

Railway groups resources as **Workspace** → **Project** → **Environment** (`production`, `staging`, …) → compute primitives (**Service**, **Website** for static/CDN & edge-cached dynamic frontends, **Cron Job**, **Function**) and **Bucket** (project-level S3-compatible storage).

- **URL IDs take precedence over local links.** From `https://railway.com/project/<PROJECT_ID>/service/<SERVICE_ID>?environmentId=<ENV_ID>`, extract the IDs directly and pass `--project`, `--environment`, and `--service` explicitly instead of running `railway link` (which mutates local directory state). If `environmentId` is absent from the URL, resolve it with `railway environment list --project <PROJECT_ID> --json`.
- **When no URL is given**, check `railway status --json` for the linked directory context, or `railway project list --json` / `railway list --json` across workspaces.
- **Structured output:** Pass `--json` on CLI reads and mutations (`railway api` already emits JSON and has no `--json` flag).

## Choosing an interface

| Path | Best for | Notes |
| --- | --- | --- |
| **Railway CLI (`railway`)** | Local directory deploys (`railway up`), file transfers (`service files`, `volume files`), `railway o11y` RailQL queries, `railway run` / `shell` / `ssh` / `connect`, IaC (`config`), sandboxes, database ops (`postgres`, `mysql`, `redis`, `mongo`), exact stdout | Prefer explicit `--project` / `--environment` / `--service` IDs over `railway link`. |
| **Remote MCP (`https://mcp.railway.com`)** | Account/project discovery, deployment state, RailQL (`railql-*`) and Observability dashboards, feature flags, webhooks, changelog, `railway-agent` | Uses Railway OAuth; works in cloud-agent dashboard chats where the `railway` CLI is unauthenticated by design. Pass explicit IDs rather than relying on implicit links. |
| **GraphQL (`railway api`)** | Operations lacking a CLI command or MCP tool (project/service rename, PR deploys, environment-targeted `templateDeployV2` with `workflowId`) | Inspect live types first with `railway api search` and `railway api describe`. |

## Auth and CLI ownership

- Check auth with `railway whoami --json` (shows workspaces and IDs). For interactive sign-in/sign-up, run `railway login` (or `railway up` in a deployable directory, which chains unified OAuth + project creation); headless/SSH shells auto-switch to RFC 8628 device-code sign-in (relay the printed URL/code immediately because it expires in 10 minutes). For unattended runs, set `RAILWAY_API_TOKEN` (account/workspace) or `RAILWAY_TOKEN` (project-scoped; read-only for tracing and incompatible with `railway agent` or SSH key management).
- Check CLI updates with `railway upgrade --check` and `railway autoupdate status`. When `railway` is installed through a package manager (such as Homebrew), upgrade through that package manager rather than `railway upgrade` so the package manager's binary stays intact; skip `railway skills` / `railway setup agent` whenever skills are already managed by a plugin marketplace or repository checkout so symlinked skill directories are not overwritten.

## Quick command map

```bash
# Discovery & context
railway whoami --json
railway project list --json
railway status --json
railway service list --project <proj> --environment <env> --json
railway environment config --project <proj> --environment <env> --json

# Provision & configure
railway init --name <project> --workspace <workspace>
railway add --service <name> --json
railway add --database postgres --json                       # postgres|redis|mysql|mongo; one per call
railway variable list --service <svc> --json                 # prints raw values (redacted for sealed)
printf "%s" "$SECRET" | railway variable set KEY --stdin --service <svc> --skip-deploys
railway environment edit --service-config <svc> source.image <image:tag>
railway domain --service <svc> --json

# Deploy & operate
railway up --detach --json --service <svc> --environment <env> -m "<summary>"
railway up --ci --service <svc> --environment <env> -m "<summary>"
railway up --website --service <svc> --environment <env>     # edge-hosted static/server website
railway deployment list --service <svc> --environment <env> --limit 10 --json
railway redeploy --service <svc> --yes
railway restart --service <svc> --yes

# Logs, RailQL observability, metrics, files, cron, functions
railway o11y schema --project <proj> --environment <env> --json
railway o11y query 'logs{service=api level=error}' --since 1h --json
railway logs --service <svc> --lines 200 --json              # --build | --http | --network | --dns
railway metrics --service <svc> --since 1h --json
railway service files list /app --service <svc> --json
railway volume files list / --volume <vol> --json
railway cron list --service <svc> --json
railway functions list --environment <env>

# Databases, usage, changelog, cleanup
railway connect <db> --read-only                             # Postgres & MySQL (5.91.0+)
railway usage --workspace <ws> --json
railway changelog search <query> --json                      # no login needed
railway delete --project <proj> --yes --json                 # destructive project deletion
```

## Operational guardrails

- **Wait for terminal deployment state.** `railway up --detach` (and non-TTY `up` without `--ci`/`--json`) returns once uploaded (`QUEUED`), not when live. Track the returned deployment ID with `railway deployment list --json` in the same scope until it reaches `SUCCESS`, or triage on `FAILED`/`CRASHED` (and report `NEEDS_APPROVAL`, `SLEEPING`, or `SKIPPED` verbatim).
- **Pass `--json` on `railway add`.** Without `--json`, database creation writes nothing to stdout and looks like a stalled prompt; retrying blind provisions duplicate databases. When any `add` output looks ambiguous, check `railway service list --json` before retrying.
- **Read back after mutations.** Verify variables, config patches, domains, database HA/PITR changes, and limit edits with a matching read command rather than trusting exit code 0 alone.
- **Protect secrets in output.** `variable list --json`/`--kv`, `postgres credentials`, `mysql credentials`, and `bucket credentials` print plaintext secrets; keep them out of logs and reports. In `variable list`, `null` (JSON) or `<sealed>` (table) means a write-only sealed variable already exists—leave it alone unless intentionally rotating it.
- **Scope destructive actions.** `delete`, `service delete`, `environment delete`, `bucket delete`, `volume delete`, `config apply --confirm-destructive`, and in-place `backup restore` cannot be undone; verify exact IDs and pass `--yes` once the scope is confirmed.
- **Keep Postgres cluster-wide DDL with the operator.** Commands that alter server state (`ALTER SYSTEM SET …`, `CREATE EXTENSION …`, `DROP EXTENSION …`) belong to the operator's terminal: show the exact command, explain any restart impact, and verify read-only afterward.

## Reference routing

Load the relevant reference file before executing workflows beyond the quick map above:

| Task | Reference | Covers |
| --- | --- | --- |
| Provision projects, services, storage, networking, webhooks | [setup-and-configure.md](references/setup-and-configure.md) | `init`, `add`, templates, volumes & `volume files`, `service files`, buckets, functions, cron, environments, variables, `environment edit` schema, domains, private networking, TCP proxies, static outbound IPs/IPv6, CDN, WAF, Edge Rules, MCP webhooks |
| Deploy code, websites, tune builds, triage failures | [deploy-and-operate.md](references/deploy-and-operate.md) | `up --detach`/`--ci`/`--website` (Websites static/dynamic, `_redirects`/`_headers`/`vercel.json`), deployment polling, `redeploy`/`restart`/`down`, Railpack/Dockerfile/monorepo/watchPatterns, `logs` (`--build`/`--http`/`--network`/`--dns`), `metrics`, `ssh` + keys, failure triage & auth recovery |
| Query logs, metrics, HTTP, flows, DNS, or traces with RailQL | [railql.md](references/railql.md) | `railway o11y schema|check|query` (CLI `5.78+`, deprecated legacy filter syntax) and MCP `railql-*` tools, sources, filters, rollups, stages, replacing legacy MCP tools, investigation recipes, Observability dashboard panels, error codes |
| Manage Postgres, MySQL, Redis, or MongoDB | [databases.md](references/databases.md) | Postgres (`pitr`, `ha`, `pgbouncer`, `credentials --read-only`), MySQL (`ha`, `pitr`, `credentials --read-only` in `5.91.0+`), Redis (`ha`), MongoDB (`ha`), `railway connect` (`--ssh`, `--tunnel-only`, `--read-only`), Remote MCP database tools (audit, extensions, concurrent indexes, major-version upgrades, password rotation), local `history` |
| Set up or inspect OpenTelemetry tracing on Railway | [tracing.md](references/tracing.md) | Per-env `railway trace` / MCP `get-tracing`/`set-service-tracing`/`get-tracing-coverage`, SDK-only path (eBPF auto-instrumentation is off), injected `OTEL_*` vars, Bun Functions, IaC `tracing` block, sampling, reading traces |
| Author or migrate Infrastructure as Code | [iac.md](references/iac.md) | `.railway/railway.{ts,py,go}`, DSL helpers, `config init|pull|plan|apply|migrate|partials`, saved plans for CI, migrating past the 2026-12-01 legacy `railway.json`/`railway.toml` cutoff |
| Use ephemeral sandboxes or cloud agent VMs | [sandbox-and-cloud-agents.md](references/sandbox-and-cloud-agents.md) | Priority Boarding gates, `railway sandbox` (create, ssh, exec/detach, templates, fork, checkpoints, forward, destroy, HTTP API) and `railway ca` / `railway code` (lifecycle, desktop SSH, async `ca task`, OpenCode, VM credential boundary) |
| Manage feature flags or billing usage / caps | [feature-flags-and-usage.md](references/feature-flags-and-usage.md) | `railway flag` / Signals MCP + CEL/`bucket(key)` rollouts + SDK reads; `railway usage` / `projects` / `limit` (workspace compute vs Railway Agent caps) |
| Query GraphQL API, changelog, docs, or Central Station | [api-and-docs.md](references/api-and-docs.md) | `docs.railway.com/llms.txt` & `*.md`, `railway changelog` / MCP changelog tools, `railway api` schema search/describe/mutations, template search & `templateDeployV2`, Central Station |
