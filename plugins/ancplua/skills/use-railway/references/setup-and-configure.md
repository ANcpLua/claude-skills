# Setup and configure

Provision projects, services, storage, functions, cron jobs, variables, domains, networking, and webhooks. Checked against Railway CLI `5.91.2`, `docs.railway.com/storage-buckets.md`, and Railway Changelog `#0321` on 2026-12-19.

## Projects and services

```bash
railway init --name <project> --workspace <workspace-id-or-name>
railway link --project <project-id> --environment <env>          # optional local link
railway add --service <name> --json                              # empty service
railway add --database postgres --json                           # postgres|redis|mysql|mongo; one per call
railway service list --project <proj> --environment <env> --json
railway service source connect --repo owner/repo --branch main --service <svc>
railway service source disconnect --service <svc>
railway service delete --service <svc> --environment <env> --yes --json
railway delete --project <project-id> --yes --json               # deletes whole project
```

- `--database` is cumulative (`--database postgres --database redis` creates both); pass one per call and include `--json`. If output looks ambiguous, check `railway service list --json` before retrying.
- For prebuilt images, configure `source.image` on an empty service:
  ```bash
  railway environment edit --project <proj> --environment <env> --service-config <svc> source.image ghcr.io/org/app:tag
  ```
- For templates, discover via `railway templates search <query> --verified true --json` (no auth needed) and deploy with `railway deploy --template <code>`. See [api-and-docs.md](api-and-docs.md) for GraphQL `templateDeployV2` or project/service renames.

## Environments and variables

```bash
railway environment list --json   # linked project only; for another one: railway project list --json
railway environment new staging --duplicate production --json
railway environment delete staging --yes --json
railway environment config --environment <env> --json   # linked project only, no --project (5.91.2)

railway variable list --service <svc> --environment <env> --json # prints raw values
railway variable set KEY=value --service <svc> --skip-deploys
printf "%s" "$SECRET" | railway variable set API_KEY --stdin --service <svc> --skip-deploys
railway variable delete KEY --service <svc>                      # check list first for idempotency
```

- Variable writes trigger a redeploy unless `--skip-deploys` is passed. An empty assignment (`KEY=`) sets an empty string, not a deletion.
- Sealed variables appear as `null` in JSON or `<sealed>` in table output; they are already stored write-only.
- **Template references** (case-sensitive service names; `${{...}}` also interpolates inside JSON-valued variables such as `NAMI_OTLP_PROJECT_KEYS`, verified live 2026-12-18):
  - Same service: `${{KEY}}`
  - Shared variable: `${{shared.KEY}}`
  - Another service / database: `${{Postgres.DATABASE_URL}}`, `http://${{nami.RAILWAY_PRIVATE_DOMAIN}}:4318`, `${{nami.NAMI_INGEST_KEY}}`
- **Railway-injected runtime variables:** `RAILWAY_PUBLIC_DOMAIN`, `RAILWAY_PRIVATE_DOMAIN`, `RAILWAY_TCP_PROXY_DOMAIN`, `RAILWAY_TCP_PROXY_PORT`, `RAILWAY_PROJECT_ID`, `RAILWAY_ENVIRONMENT_ID`, `RAILWAY_ENVIRONMENT_NAME`, `RAILWAY_SERVICE_ID`, `RAILWAY_SERVICE_NAME`, `RAILWAY_DEPLOYMENT_ID`, `RAILWAY_REPLICA_ID`, `RAILWAY_REPLICA_REGION`, `RAILWAY_GIT_COMMIT_SHA`/`AUTHOR`/`COMMIT_MESSAGE`/`BRANCH`, `RAILWAY_VOLUME_MOUNT_PATH`/`NAME`.

## Service config patches (`environment edit`)

Inspect `railway environment config --json` before editing. Use dot-paths for single fields (prompts interactively for `Apply changes now?`), or pipe a JSON patch keyed by **service ID** (from `railway service list --json`, not name) on stdin for non-interactive multi-field updates:

```bash
railway environment edit --project <proj> --environment <env> --service-config <svc> deploy.startCommand "bun run start"
railway environment edit --project <proj> --environment <env> --json <<'JSON'
{"sharedVariables":{"API_BASE":{"value":"https://example.com"}},"services":{"<service-id>":{"build":{"builder":"DOCKERFILE","dockerfilePath":"src/Dockerfile"},"deploy":{"healthcheckPath":"/health","numReplicas":2}}}}
JSON
```

Pass `--stage` to stage without deploying, or `--message "<msg>"` to annotate the commit.

| Section | Typed keys |
| --- | --- |
| `source` | `image`, `repo`, `branch`, `rootDirectory`, `checkSuites` (bool), `commitSha`, `autoUpdates.type` (`disabled`\|`patch`\|`minor`) |
| `build` | `builder` (`RAILPACK`\|`DOCKERFILE`\|`NIXPACKS`), `buildCommand`, `dockerfilePath`, `watchPatterns` (string[]), `nixpacksConfigPath` |
| `deploy` | `startCommand`, `preDeployCommand`, `healthcheckPath`, `healthcheckTimeout` (int), `overlapSeconds` (int; set `0` for single-writer DuckDB/SQLite volumes), `drainingSeconds` (int), `numReplicas` (int), `restartPolicyType` (`ON_FAILURE`\|`ALWAYS`\|`NEVER`), `restartPolicyMaxRetries` (int), `sleepApplication` (bool), `cronSchedule`, `multiRegionConfig` (`{"us-west2":{"numReplicas":2},"europe-west4-drams3a":{"numReplicas":1}}`) |
| `variables` | `variables.<KEY>.value`, `.isOptional`, `.isSealed` (`null` deletes) |
| `volumeMounts` | `volumeMounts.<vol-id>.mountPath` |

Region identifiers: `us-west2` (Oregon), `us-east4-eqdc4a` (Virginia), `europe-west4-drams3a` (Netherlands), `asia-southeast1-eqsg3a` (Singapore).

## Volumes, buckets, and service files

```bash
# Volumes (mount paths start with `/`; on CLI 5.91.2, `--service` goes before `add` and `--volume` before `list`/`download`/`upload`/`delete`)
railway volume list --json
railway volume --service <svc> add --mount-path /data --json
railway volume --project <p> --environment <e> files --volume <vol> list / --json
railway volume --project <p> --environment <e> files --volume <vol> download /backup.tar ./backup.tar --json
railway volume --project <p> --environment <e> files --volume <vol> upload ./backup.tar /backup.tar --json
railway volume --project <p> --environment <e> files --volume <vol> delete /backup.tar --yes --json
railway volume delete --volume <vol> --yes --json

# Service filesystem (running container)
railway service files list /app --service <svc> --json
railway service files download /app/data.db ./data.db --service <svc> --json
railway service files upload ./seed.db /app/seed.db --service <svc> --json
railway service files rename /app/a /app/b --service <svc> --json
railway service files delete /app/a --service <svc> --yes --json

# Buckets (project-level S3-compatible storage on the linked project; regions: sjc|iad|ams|sin; pass -e/--environment to target an environment)
railway bucket list --environment <env> --json
railway bucket create <name> --region iad --environment <env> --json
railway bucket info --bucket <name> --environment <env> --json
railway bucket credentials --bucket <name> --environment <env> --json                    # prints secretAccessKey; keep private
railway bucket credentials --bucket <name> --environment <env> --read-only --json        # shows existing read-only keys; keep private
railway bucket credentials --bucket <name> --environment <env> --read-only --reset --yes # creates or regenerates read-only keys; pass --2fa-code if 2FA enabled
railway bucket delete --bucket <name> --environment <env> --yes                          # pass --2fa-code if 2FA enabled
```

- **Bucket read-only credentials:** read/list objects only (writes, deletes, and CORS/lifecycle edits return `AccessDenied`). Adding read-only credentials enables them across every environment with isolated per-environment key pairs; reference them as `${{Bucket.READ_ONLY_ACCESS_KEY_ID}}` and `${{Bucket.READ_ONLY_SECRET_ACCESS_KEY}}` (sharing `BUCKET`, `ENDPOINT`, `REGION`). On CLI `5.91.2`, `railway bucket credentials` takes `-b`/`--bucket` and `-e`/`--environment` (no `--project` flag; operates on the linked project): `--read-only` displays existing read-only credentials, while `--read-only --reset --yes` creates them if absent or regenerates the target environment's read-only key pair, invalidating the old secret immediately and redeploying services referencing it while leaving read-and-write credentials untouched. Keep command output out of logs and reports.
- **Bucket CORS & lifecycle (TTL) rules:** configured per environment on a deployed bucket in **Settings → Browser access (CORS)** (exact origin matching, no wildcard subdomain patterns) and **Delete old files (lifecycle rules)** (up to 10 rules per bucket instance; folder prefix without leading `/`, evaluated at midnight UTC, deletions are permanent). Dashboard UI edits stage with environment changes; the same rules can also be managed in `.railway/railway.ts` IaC (`corsRules` / `expiryRules`; see [iac.md](iac.md)) or applied directly via S3 API using the bucket's **read-and-write** credentials and `--endpoint-url https://t3.storageapi.dev` (`aws s3api put-bucket-cors` / `put-bucket-lifecycle-configuration`, which replace all rules of that kind).
- **Remote MCP bucket tools:** `list-bucket-files` and `get-bucket-file` on `https://mcp.railway.com` browse folders, read files, and fetch download links.

Interactive TUI browsers (`railway volume browse /`, `railway service files browse /app`) are for human terminals; use `list`/`download`/`upload` with `--json` from agent sessions. Railway mounts volumes owned by `root:root`—non-root/chiseled images (`USER app`, UID `1654`) need `RAILWAY_RUN_UID=0` to write cleanly without manual `chown`.

## Functions and cron services

```bash
# Functions (single-file Bun services)
railway functions list --environment <env>
railway functions new --path ./fn.ts --name my-fn --http true
railway functions push --path ./fn.ts
railway functions pull
railway functions delete

# Cron services
railway cron list --service <svc> --environment <env> --limit 20 --json
railway cron run --service <svc> --environment <env> --yes --json            # enqueues immediately; appears in list after a few minutes
```

## Domains, networking, CDN, and WAF

- **Browser → service:** public domain (`railway domain`).
- **Service → service / database:** private networking (`${{svc.RAILWAY_PRIVATE_DOMAIN}}`, resolves on Railway's internal IPv6/private mesh; make sure the target listens on `::` or dual-stack so internal IPv6 connects cleanly). Frontends running in browsers cannot reach `*.railway.internal`.

```bash
# Domains (one *.up.railway.app per service; multiple custom domains allowed)
railway domain --service <svc> --json
railway domain api.example.com --service <svc> --port 8080 --json
railway domain list --service <svc> --json
railway domain status api.example.com --service <svc> --json
railway domain certificate retry api.example.com --service <svc> --json
railway domain delete api.example.com --service <svc> --yes --json

# Private networking, TCP proxies (one per service instance), outbound static IP / IPv6
railway private-network status --service <svc> --json
railway private-network update <prefix-without-.internal> --service <svc> --json
railway tcp-proxy create --service <svc> --port 5432 --json
railway tcp-proxy list --service <svc> --json
railway outbound-network static-ip enable --service <svc> --json             # redeploy to activate
railway outbound-network ipv6 enable --service <svc> --json                  # staged; commit edit to redeploy

# CDN, WAF, & Edge Rules (require an applied public domain)
railway cdn enable --service <svc> --json
railway cdn purge all --service <svc> --json
railway waf under-attack enable --service <svc> --duration 1h --json         # may return 429 to API clients/webhooks
railway waf under-attack disable --service <svc> --json
```

- **Edge Rules** (`docs.railway.com/networking/edge-rules.md`): configure ordered per-service/per-environment HTTP rules (`ipv4.src`, `http.host`, `http.path`, `http.header` → terminal `block`/`allow`/`challenge`/`redirect`, or non-terminal `cache_override`) in **Settings → Edge → Edge Rules** (UI or `version: 1` JSON ruleset up to 64 KiB; propagates in seconds).

## Project webhooks (MCP / GraphQL)

There is no `railway webhook` CLI command; manage project-scoped webhooks via Remote MCP (`list-webhooks`, `create-webhook`, `update-webhook`, `test-webhook`, `delete-webhook`) or GraphQL (`notificationRuleCreate`/`Update`, `webhookTest`).

- Run `test-webhook` before creating: responses outside `2xx`/`3xx` fail delivery and pause the endpoint for 24h after repeated failures.
- Up to 20 custom headers (RFC 9110 names ≤128 chars; values ≤4096 chars, no CR/LF; `Host`, `Content-Type`, `Content-Length`, hop-by-hop headers, `proxy-*`, and `x-railway-*` are refused). Header values are write-only; in `update-webhook`, pass `null` for an existing header name to keep its stored secret while editing other headers (`update-webhook` replaces the full header map).
