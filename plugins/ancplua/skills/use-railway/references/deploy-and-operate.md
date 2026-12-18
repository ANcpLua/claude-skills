# Deploy and operate

Ship code, configure builds, check health, inspect logs and metrics, SSH into containers, and recover from failures. Checked against Railway CLI `5.91.0` on 2026-12-18.

## Deploy code

```bash
railway up --detach --json --service <svc> --environment <env> -m "<summary>"
railway up --ci --service <svc> --environment <env> -m "<summary>"
railway up ./apps/api --path-as-root --service api --environment production --detach --json -m "<summary>"
railway up --website --service <svc> --environment <env> --detach --json     # Website: static sites free on CDN + edge-cached dynamic frontends
railway up --new --name <project> --detach --json                            # fresh project + service even if linked
```

- `--project <id>` requires `--environment <env>` alongside it.
- `railway up` respects `.gitignore`: local files matched by `.gitignore` (such as `*.nupkg` in a local NuGet feed) are excluded from the upload archive unless un-ignored (`!local-feed/*.nupkg`).
- `--detach` (alias `--no-wait`) returns as soon as the archive uploads (`QUEUED`). Non-TTY `railway up` without `--ci`/`--json` also detaches.
- **Verify deployment outcome:** capture `deploymentId` from `--detach --json` and poll in the same scope:
  ```bash
  railway deployment list --project <proj> --environment <env> --service <svc> --limit 10 --json
  ```
  - In progress: `QUEUED`, `INITIALIZING`, `WAITING`, `BUILDING`, `DEPLOYING` — poll every 10–15s.
  - Terminal success: `SUCCESS`.
  - Failure: `FAILED`, `CRASHED` — fetch scoped logs and triage below.
  - Other: `NEEDS_APPROVAL` (stop polling, report approval needed), `SKIPPED` (watch patterns didn't match), `SLEEPING`, `REMOVING`, `REMOVED`.
- `--ci` (and `--json` on authenticated deploys) streams build logs and falls back to HTTP status polling if the log WebSocket drops; use a bounded command timeout.

### Manage releases

```bash
railway redeploy --service <svc> --yes                    # rebuilds latest deployment
railway redeploy --service <svc> --from-source --yes      # pulls latest Git commit or Docker image tag
railway restart --service <svc> --yes                     # restarts container without rebuilding
railway down --service <svc> --yes                        # removes latest deployment (keeps service)
```

## Build configuration and monorepos

Railway defaults to **Railpack** (`RAILPACK`). Use `DOCKERFILE` when the repo ships a Dockerfile (`NIXPACKS` is legacy).

```bash
railway environment edit --service-config <svc> build.builder DOCKERFILE
railway environment edit --service-config <svc> build.dockerfilePath "src/app/Dockerfile"
railway environment edit --service-config <svc> build.buildCommand "bun run build"
railway environment edit --service-config <svc> deploy.startCommand "bun run start"
railway environment edit --service-config <svc> build.watchPatterns '["apps/api/**","packages/shared/**"]'
```

- **Isolated monorepo** (independent subfolders): set `source.rootDirectory` to `/apps/api`.
- **Shared monorepo** (workspace imports from sibling packages): leave `rootDirectory` unset and scope via `build.buildCommand` / `deploy.startCommand` (`bun run --filter api build`, `pnpm --filter api build`, `npx turbo run build --filter=api`) plus `build.watchPatterns`.
- **Railpack variables:** `RAILPACK_NODE_VERSION`, `RAILPACK_PYTHON_VERSION`, `RAILPACK_GO_BIN`, `RAILPACK_STATIC_FILE_ROOT`, `RAILPACK_SPA_OUTPUT_DIR`, `RAILPACK_PACKAGES`, `RAILPACK_BUILD_APT_PACKAGES`, `RAILPACK_DEPLOY_APT_PACKAGES`. Reference: `https://railpack.com/llms.txt`.

### Websites (`railway up --website`)

Websites auto-detect **static** (zero containers, 28 edge locations, free unmetered static bandwidth/requests) vs **dynamic** (server container behind Railway's CDN) on every Railpack deploy, or can be overridden in Settings (**Website type**, **Output directory**, **Fallback file** or `none`, custom `404.html`).

- **Routing & headers:** Place `_redirects` / `_headers` in the build output directory, or `vercel.json` (`redirects`, `rewrites`, `headers`, `cleanUrls`, `trailingSlash`) at repo root. Releases flip an atomic edge pointer so rollbacks take effect without cache purges.
- **Limits & auth:** Static releases cap at 25 MiB per file, 1 GiB uncompressed total, and 2,048 compiled rules (256 KiB JSON). Railway Authentication is unavailable on Website services—use Edge Rules (`docs.railway.com/networking/edge-rules.md`) or app-level auth.

## Health snapshot, logs, and metrics

When RailQL is enabled (`railway o11y` or MCP `railql-query`), prefer [railql.md](railql.md): Railway has deprecated the legacy `@field:value` log filter syntax (`railway logs --filter`, `railway trace list --filter`) in favor of RailQL. `railway logs` and `railway metrics` remain useful for quick bounded terminal checks and accounts without RailQL.

```bash
railway status --project <proj> --environment <env> --json
railway service list --project <proj> --environment <env> --json
railway deployment list --project <proj> --environment <env> --service <svc> --limit 10 --json
```

### Bounded logs (pass `--lines`, `--since`, or `--until` so the CLI exits instead of streaming)

```bash
railway logs --service <svc> --lines 200 --json                              # runtime logs
railway logs --service <svc> --build --latest --lines 400 --json             # build logs (even if failed)
railway logs --service <svc> --since 1h --lines 200 --filter "@level:error" --json
railway logs --service <svc> --http --status ">=400" --lines 100 --json
railway logs --service <svc> --http --request-id <id> --lines 20 --json
railway logs --service <svc> --network --status dropped --lines 100 --json   # service-level; omit --latest / deployment ID
railway logs --service <svc> --dns --status failed --zone internal --lines 100 --json
```

Filter flags:
- **HTTP (`--http`):** `--method`, `--status` (`200`, `>=400`, `500..599`), `--path`, `--request-id`, `--filter` (`@totalDuration:>=1000`, `@srcIp`, `@edgeRegion`, `-@method:OPTIONS`).
- **Network (`--network`):** `--protocol` (`tcp|udp|icmp|icmpv6`), `--direction` (`ingress|egress`), `--peer` (`<svc>|internet|dns|edge-proxy`), `--peer-kind`, `--port`, `--status ok|dropped`, `--dropped true`, `--src`/`--dst`/`--host`, `--drop-cause`.
- **DNS (`--dns`):** `--qname`, `--domain`, `--qtype`, `--rcode` (`NXDOMAIN`, `SERVFAIL`), `--zone internal|external`, `--status ok|failed`.

### Metrics

```bash
railway metrics --service <svc> --since 1h --json
railway metrics --service <svc> --since 6h --cpu --memory --raw --json
railway metrics --service <svc> --http --method POST --path /api/users --json
railway metrics --all --environment production --json
```

Flags `--cpu`, `--memory`, `--network`, `--volume`, `--http` combine freely. Leave `--watch` for interactive terminals (conflicts with `--json`/`--raw`).

## SSH and SSH keys

```bash
railway ssh --service <svc> --environment <env> -- "printenv | sort"
railway ssh --service <svc> --environment <env> --session debug-shell
railway ssh keys list
railway ssh keys add --key ~/.ssh/id_ed25519.pub --name laptop
railway ssh keys github
railway ssh keys remove <key-id> --2fa-code <code>
```

Workspace-owned keys take `--workspace <id>` and require workspace Admin access; SSH key management requires `railway login` or `RAILWAY_API_TOKEN` (not `RAILWAY_TOKEN`). Services deployed from private-image templates with hidden registry credentials have SSH disabled and their Docker image source locked.

## Failure triage and recovery

Classify before changing config:

| Class | First check | Common fixes |
| --- | --- | --- |
| **Build failure** | `railway logs --latest --build --lines 400 --json` | Lockfile/deps, `build.builder`, `build.buildCommand`, `build.dockerfilePath`, `source.rootDirectory` |
| **Runtime crash** | `railway logs --latest --lines 400 --json` + `railway variable list --service <svc> --json` | `deploy.startCommand`, missing env vars, port mismatch (listen on `$PORT` and `0.0.0.0`/`::`), failing upstream dependency |
| **Config regression** | `railway environment config --json` | Compare changed keys/types (e.g. `numReplicas` is an int, not string) |
| **Networking / DNS** | `domain status`, `private-network status`, `logs --network --status dropped`, `logs --dns --status failed` | Target port mismatch, private IPv6 listener (`::`, or YAML-quoted `["0.0.0.0","::"]` for Elasticsearch), missing redeploy after outbound IP change |
| **CDN / WAF (`429` or stale cache)** | `cdn status`, `waf under-attack status`, `curl -I https://<domain>/`, `curl https://<domain>/.railway/cdn-trace?json` | `x-cache: HIT` skipped origin; Under Attack Mode blocks API/webhook clients |
| **Auth / access error** | Check error code | `OAUTH_INSUFFICIENT_GRANT` means the session lacks access to that workspace/resource (check IDs/membership rather than re-running the same login); transient refresh errors do not mean revoked access |

After applying a fix, trigger or wait for deployment, confirm `SUCCESS` in `railway deployment list --json`, and verify fresh runtime logs or the service's `/health` endpoint.
