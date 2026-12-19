# API, Changelog, Docs, and Templates

Snapshot checked on 2026-12-19 against Railway CLI `5.91.2`, `railwayapp/railway-skills` (`a4064f2`), and `docs.railway.com`.

## Official documentation

Append `.md` to any `docs.railway.com` URL to fetch clean Markdown directly:

- **Doc index (start here):** `https://docs.railway.com/llms.txt` — index of every current `.md` doc page
- **Full docs export:** `https://docs.railway.com/llms-full.txt` (or `https://docs.railway.com/api/llms-docs.md`)
- **Direct pages:** `https://docs.railway.com/<path>.md` (e.g., `websites.md`, `cli/observability.md`, `networking/edge-rules.md`, `ai/agent-database-tools.md`, `cloud-agents/tasks.md`, `infrastructure-as-code/reference.md`)
- **Site exports:** `https://railway.com/llms.txt`, `https://railway.com/llms-templates.md`, `https://railway.com/llms-changelog.md`, `https://blog.railway.com/llms-blog.md`

Common doc paths: `cli`, `cli/<cmd>`, `projects`, `deployments`, `variables`, `volumes`, `storage-buckets`, `functions`, `infrastructure-as-code`, `observability/railql`, `observability/tracing`, `databases/postgresql`, `networking/public-networking`, `networking/private-networking`, `networking/domains`, `networking/cdn`, `networking/waf`, `networking/outbound-networking`.

Fetch official docs first for product behavior; treat Central Station threads below as anecdotal.

## Queryable changelog

Check recent Railway releases through MCP, CLI, or the public GraphQL endpoint instead of scraping `railway.com/changelog`:

- **Remote MCP:** `list-changelog-entries` (`limit` 1–50, optional `query`) and `get-changelog-entry` (`slug`, returns full Markdown `content`).
- **CLI (no login or link required):**
  ```bash
  railway changelog --json                             # newest 20 entries
  railway changelog list --limit 10 --json
  railway changelog search railql --json               # searches titles, descriptions, content
  railway changelog describe <slug> --json             # full Markdown entry + metadata
  ```
- **Public GraphQL (no auth required):**
  ```bash
  curl -sS -X POST https://backboard.railway.com/graphql/v2 \
    -H 'content-type: application/json' \
    -d '{"query":"query($limit: Int, $query: String) { changelogEntries(limit: $limit, query: $query) { title slug publishedAt description url } }","variables":{"limit":10,"query":"railql"}}'
  ```
  Single entry: `changelogEntry(slug: String!)`.

## GraphQL via `railway api`

Use `railway api` for operations that dedicated CLI commands and MCP tools do not cover. Inspect the live schema before authoring unfamiliar queries so field and input shapes match the current API:

```bash
railway api search projectUpdate --kind mutation
railway api describe ProjectUpdateInput
railway api describe Mutation.projectUpdate
railway api schema --compact

railway api '<query>' --variables '{"id":"<id>"}'
railway api --file query.graphql --variables @variables.json
railway api --file query.graphql --raw-var id=<id> --var enabled=true
```

- Output is JSON by default (there is no `--json` flag; `--compact` removes indentation).
- `--var` parses JSON values when valid; `--raw-var` keeps strings verbatim. Queries can also be piped via stdin; `--operation-name` selects from multi-operation documents.
- GraphQL `errors` exit non-zero; omit `--allow-errors` when verifying whether a mutation succeeded. Read back state before retrying an uncertain mutation.

### Common mutations without a dedicated CLI command

**Project settings** (`name`, `isPublic`, `prDeploys`, `botPrEnvironments`):
```bash
railway api \
  'mutation updateProject($id: String!, $input: ProjectUpdateInput!) {
    projectUpdate(id: $id, input: $input) { id name isPublic prDeploys botPrEnvironments }
  }' \
  --variables '{"id":"<project-id>","input":{"name":"new-name","prDeploys":true}}'
```

**Service rename / icon** (`name`, `icon` URL such as `https://devicons.railway.app/postgres`):
```bash
railway api \
  'mutation updateService($id: String!, $input: ServiceUpdateInput!) {
    serviceUpdate(id: $id, input: $input) { id name icon }
  }' \
  --variables '{"id":"<service-id>","input":{"name":"new-name"}}'
```

**Programmatic service creation** (`projectId`, optional `name`, `source.image` or `source.repo`, `branch`, `environmentId`):
```bash
railway api \
  'mutation createService($input: ServiceCreateInput!) {
    serviceCreate(input: $input) { id name }
  }' \
  --variables '{"input":{"projectId":"<project-id>","name":"worker","source":{"image":"nginx:latest"}}}'
```

### Custom metrics query (fallback when RailQL / `railway metrics` cannot express it)

Prefer [railql.md](railql.md) or `railway metrics` first. When GraphQL is needed:

```bash
railway api \
  'query metrics($environmentId: String!, $serviceId: String, $startDate: DateTime!, $endDate: DateTime, $sampleRateSeconds: Int, $averagingWindowSeconds: Int, $groupBy: [MetricTag!], $measurements: [MetricMeasurement!]!) {
    metrics(environmentId: $environmentId, serviceId: $serviceId, startDate: $startDate, endDate: $endDate, sampleRateSeconds: $sampleRateSeconds, averagingWindowSeconds: $averagingWindowSeconds, groupBy: $groupBy, measurements: $measurements) {
      measurement tags { serviceId deploymentId region } values { ts value }
    }
  }' \
  --variables '{"environmentId":"<env-id>","serviceId":"<svc-id>","startDate":"2026-12-18T00:00:00Z","measurements":["CPU_USAGE","MEMORY_USAGE_GB"]}'
```

`MetricMeasurement`: `CPU_USAGE`, `CPU_LIMIT`, `MEMORY_USAGE_GB`, `MEMORY_LIMIT_GB`, `NETWORK_RX_GB`, `NETWORK_TX_GB`, `DISK_USAGE_GB`, `EPHEMERAL_DISK_USAGE_GB`, `BACKUP_USAGE_GB`. `MetricTag` for `groupBy`: `SERVICE_ID`, `DEPLOYMENT_ID`, `DEPLOYMENT_INSTANCE_ID`, `REGION`.

## Templates

Prefer the CLI for search (no login required), deploy, and managing owned templates:

```bash
railway templates search redis --verified true --json
railway templates search --category Storage --limit 10 --after <cursor> --json
railway deploy --template <template-code>

railway templates list --json
railway templates create --project <proj> --environment production --json
railway templates publish <id> --category Other --description "..." --readme-file README.md --json
railway templates update <id> --category Other --description "..." --readme-file README.md --json
railway templates unpublish <id-or-code> --yes --json
railway templates delete <id-or-code> --yes --json
```

Common codes: `postgres`, `redis`, `mysql`, `mongodb`, `minio`, `n8n`, `ghost`, `strapi`, `uptime-kuma`, `umami`.

- **Template variable functions (`docs.railway.com/templates/create.md`):** `${{secret(length?, alphabet?)}}` generates random secrets at deploy time (default 32 alphanumeric chars; also supports custom hex/base64 alphabets) and `${{randomInt(min?, max?)}}` generates random integers. Combine flat `${{secret(32)}}` keys with `${{KEY}}` interpolation inside JSON variables so sibling services can reference keys directly (`${{nami.NAMI_INGEST_KEY}}`).
- **Private Docker image templates:** Templates can attach hidden registry credentials so users deploy without seeing credentials; Railway disables SSH and locks the Docker image source on those deployed services.
- **Template metrics & Open Source Partners (`docs.railway.com/templates/partners.md`):** Track deployments, earnings, and support health under Workspace Templates → Edit → Metrics. Verified OSS partner templates earn 15% base usage kickback + 10% support bonus (25% total) and require a standalone Railway deployment guide in project docs.

### GraphQL template deploy into a specific environment (`templateDeployV2`)

1. Fetch template ID and config object:
   ```bash
   railway api 'query template($code: String!) { template(code: $code) { id serializedConfig } }' \
     --variables '{"code":"postgres"}'
   ```
2. Deploy (`serializedConfig` is the raw JSON object, not a string; fetch `workspaceId` via `project(id) { workspaceId }`):
   ```bash
   railway api 'mutation deploy($input: TemplateDeployV2Input!) { templateDeployV2(input: $input) { projectId workflowId } }' \
     --variables '{"input":{"templateId":"<id>","serializedConfig":<obj>,"projectId":"<proj>","environmentId":"<env>","workspaceId":"<ws>"}}'
   ```

## Central Station (community)

Use for community workarounds or prior incident discussions; verify operational decisions against official docs.

```bash
# Search or list recent threads (sort: recent_activity|newest|highest_votes; topic: questions|feedback|community|billing)
curl -sS 'https://station-server.railway.com/gql' -H 'content-type: application/json' \
  -d '{"query":"{ threads(first: 10, sort: recent_activity, search: \"<term>\") { edges { node { slug subject status upvoteCount topic { slug displayName } } } } }"}'

# Read one thread as Markdown (web URL: https://station.railway.com/<topic_slug>/<thread_slug>)
curl -sS 'https://station-server.railway.com/api/threads/<slug>?format=md'

# Full public export
curl -sS 'https://station-server.railway.com/api/llms-station'
```
