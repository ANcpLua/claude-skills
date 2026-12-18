# Tracing

Snapshot checked on 2026-12-18 against Railway CLI `5.91.0`, `railwayapp/railway-skills` (`a4064f2`), and `docs.railway.com/observability/tracing`.

Trace requests from Railway's edge through services and into downstream dependencies. Tracing is a preview feature: if a project has no **Traces** tab, enable **Tracing** in Priority Boarding first.

## What Railway records vs. SDK requirement

- **Edge and proxy spans (automatic on public domains).** For every sampled request to a traced service's public domain, Railway's edge records a server span (method, path, status, cache result, upstream) and the regional proxy records its hop. The edge forwards a W3C `traceparent` header to the service and stamps `x-railway-trace-id` on the response. Private-only services do not get edge spans; their SDK spans join traces propagated over the private network.
- **Service spans require an OpenTelemetry SDK.** As of 2026-11-18, eBPF automatic instrumentation (OBI) sits behind the project-level **Tracing Auto Instrumentation** flag, which is off for all projects. Passing `autoInstrumentationEnabled: true`, `railway trace enable --auto-instrument`, or IaC `autoInstrumentation: true` errors without that flag. Enable tracing alone and instrument with an OpenTelemetry SDK; if asked for no-code auto-instrumentation, report that it is currently unavailable.

## Enable tracing (per service, per environment)

`tracingEnabled` is set per service instance (per service **and** per environment). Enabling a service in `production` does not enable it in `staging`. There is no project-wide default or sample rate.

### Remote MCP (preferred when available; required in cloud-agent dashboard chats)

| Tool | Role | Purpose |
| --- | --- | --- |
| `get-tracing` | viewer | Lists `tracingEnabled` per service in `environmentId` (defaults to `production`; pass explicit `environmentId` for other environments). |
| `set-service-tracing` | member | Sets `tracingEnabled` for one service in one environment. Omit `autoInstrumentationEnabled`. |

`describe-service` also includes tracing state for one service in its target environment.

### Railway CLI

```bash
railway trace status                                        # linked service & environment
railway trace status --all --json                           # all services + last edge/app span
railway trace enable --service <svc> --environment <env>
railway trace enable --all --environment staging
railway trace disable --service <svc> --environment <env>
```

- `--all` and `--service` are mutually exclusive; pass `--project <id> --environment <env>` together when unlinked.
- Mutating tracing requires a user or workspace token; `RAILWAY_TOKEN` (project token) is read-only.
- Avoid `--auto-instrument` (errors without the project flag).

### GraphQL fallback (`railway api`)

```bash
railway api \
  'mutation traceInstance($serviceId: String!, $environmentId: String!) {
    serviceInstanceUpdate(serviceId: $serviceId, environmentId: $environmentId,
      input: { tracingEnabled: true })
  }' \
  --variables '{"serviceId":"<service-id>","environmentId":"<environment-id>"}'

railway api \
  'query tracing($id: String!) {
    environment(id: $id) { serviceInstances { edges { node {
      serviceId serviceName tracingEnabled autoInstrumentationEnabled
    } } } }
  }' \
  --variables '{"id":"<environment-id>"}'
```

Avoid the deprecated `Project` and `Service` tracing fields (`projectUpdate(tracingEnabled)`, `serviceUpdate(tracingEnabled)`, `tracingSampleRate`), which toggle environments indiscriminately.

### Effect timing

- Edge spans begin within seconds of enabling.
- The `OTEL_*` variables below are injected on the **next deploy** in that environment (`railway redeploy --service <svc> --yes`).

### Infrastructure as Code (`tracing` block)

In `.railway/railway.{ts,py,go}`, traced services and functions accept `tracing: { enabled: true }` (omit `autoInstrumentation`; database helpers do not carry `tracing`). Changing `enabled` plans with `deployEffect: deploy`.

Version requirements (both required):
- Railway CLI `5.63.0+`
- IaC SDK `railway` `3.12.0+` (TS), `railway-sdk` `0.3.0+` (Python), or Go SDK `v0.3.0+`

**Old-SDK hazard:** An older SDK on CLI `5.63.0+` strips `tracing` before planning, producing a surprise diff with `after: null` and `deployEffect: deploy` that disables tracing on `apply`. Upgrade the SDK and re-plan before applying. See [iac.md](iac.md).

## OpenTelemetry SDK setup

When `tracingEnabled` is on, Railway injects five variables on the next deploy:

| Variable | Value |
| --- | --- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Host-local OTLP receiver |
| `OTEL_EXPORTER_OTLP_PROTOCOL` | `http/protobuf` |
| `OTEL_EXPORTER_OTLP_HEADERS` | Receiver auth header |
| `OTEL_SERVICE_NAME` | Railway service name |
| `OTEL_SERVICE_VERSION` | Commit SHA (or deployment ID for image/CLI deploys) |

Configuration rules:
- **Let the SDK read `OTEL_*` from the environment** instead of hardcoding endpoints or headers.
- **Disable OTLP metrics and logs export:** Railway's tracing receiver accepts traces only. Set `OTEL_METRICS_EXPORTER=none` and `OTEL_LOGS_EXPORTER=none` (`railway variable set ... --skip-deploys` or MCP `set-variables` with `skipDeploys: true`) so the SDK does not log export failures.
- **User-defined endpoints override injection:** Setting `OTEL_EXPORTER_OTLP_ENDPOINT` or `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` suppresses all five injected variables (edge spans still appear; app spans go to your custom collector). Check `railway variable list --service <svc> --json` first.
- **Load the SDK before app modules** so instrumentation hooks patch imports (`--import`/`--require` or `NODE_OPTIONS` in Node, `opentelemetry-instrument` in Python, `-javaagent` in Java).
- **Keep W3C Trace Context propagation enabled** (explicit setup required in Go) so incoming `traceparent` links app spans to edge spans.

Per-language setup pages (append `.md` for Markdown): `https://docs.railway.com/observability/tracing/<lang>` for `nodejs`, `deno`, `functions`, `python`, `go`, `java`, `ruby`, `dotnet`, `rust`, `php`.

## What to instrument (three layers)

1. **Inbound work:** HTTP/gRPC server spans (usually via auto-instrumentation), plus explicit `CONSUMER`/`INTERNAL` spans for queue consumers, cron runs, and WebSocket messages, extracting `traceparent` when present.
2. **I/O (DB, cache, outgoing HTTP/gRPC, queues):** Check every client/driver in the dependency manifest—auto-instrumentation bundles skip common drivers:
   - **Node.js:** `@opentelemetry/auto-instrumentations-node` covers `pg`, `mysql2`, `ioredis`, `mongodb`, `mongoose`, `knex`, `undici`/`http`, not Prisma (add `@prisma/instrumentation`) and not `postgres.js`, Drizzle-on-postgres.js, `Bun.sql`, or Neon serverless (wrap in `CLIENT` spans with `db.system`, `db.namespace`, `db.operation.name`). ESM apps require the `@opentelemetry/instrumentation/hook.mjs` loader.
   - **Python:** Run `opentelemetry-bootstrap -a install` after `opentelemetry-distro` to install driver packages (`psycopg2`, `asyncpg`, `SQLAlchemy`, `redis`, `pymongo`, `requests`, `httpx`).
   - **Go:** Wrap explicitly (`otelsql`, `otelpgx`, `redisotel`, `otelhttp.NewTransport`).
   - **Rust:** Wrap `sqlx` queries manually (`sqlx` emits events, not spans); add `reqwest-tracing` for `reqwest`.
   - **Deno:** `OTEL_DENO=true` covers `fetch`, `Deno.serve`, `node:http`; wrap npm DB drivers separately.
   - **.NET / Java / Ruby / PHP:** Confirm driver packages (`Npgsql.OpenTelemetry`, `OpenTelemetry.Instrumentation.SqlClient`, Java agent, `opentelemetry-instrumentation-all`, `opentelemetry-auto-pdo`).
   Verify locally with `OTEL_TRACES_EXPORTER=console` before deploying so a `CLIENT` span with `db.system` proves driver patching.
3. **Logical units of work:** Wrap multi-I/O or CPU-heavy operations (`checkout`, `renderInvoice`) in `INTERNAL` spans carrying debugging attributes (`order.id`, item counts). Keep spans out of tight loops, use low-cardinality span names (`GET /users/{id}`), set `ERROR` status and record exceptions on failure, and keep secrets/PII out of attributes.

## Instrument a Function (Bun)

Railway Functions (`ghcr.io/railwayapp/function-bun:*`) run a single TypeScript file whose bare imports are turned into `package.json` and installed on every cold start. Bun has no built-in OTel auto-patching for `Bun.serve`, `fetch`, `Bun.sql`, or `Bun.redis`.

1. Enable tracing for the function in its target environment (`set-service-tracing` or `railway trace enable --service <fn>`).
2. Set `OTEL_METRICS_EXPORTER=none` and `OTEL_LOGS_EXPORTER=none` with `--skip-deploys`.
3. Read current source with `get-function-source-code` (edit `code`, not memory).
4. Pin imports with `pkg@version` (`@opentelemetry/sdk-node@0.222.0`, `@opentelemetry/api@1`, `hono@4`, `@hono/otel@1`), initialize `new NodeSDK()` + `sdk.start()` + `SIGTERM` shutdown at the top of the file, and wrap requests with `httpInstrumentationMiddleware()` (Hono) or manual `propagation.extract` / `SpanKind.SERVER` (`Bun.serve`). For outbound `fetch`, inject headers with `propagation.inject`. Cron/script functions call `await sdk.shutdown()` before exiting so batches flush.
5. Push with `update-function-source-code` or `railway functions push --path <file>` (this deploy picks up the `OTEL_*` variables).

## Sampling and export limits

- **100% edge sampling:** The edge traces every client request to a traced service and sets the `traceparent` sampled flag. Railway injects no sampler variables, so the SDK's parent-based default follows the edge.
- **Client `traceparent` override:** A sampled flag forces tracing; a cleared flag suppresses it. Force a one-off trace with a fresh random 32-hex trace ID:
  ```bash
  curl -H "traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01" https://<domain>/<path>
  ```
- **Per-replica export limit:** **1,000 spans per replica per 10 seconds** (excess is rejected with partial success). Under high volume, disable noisy instrumentations first, or set `OTEL_TRACES_SAMPLER=traceidratio` + `OTEL_TRACES_SAMPLER_ARG=<fraction>` (`parentbased_*` follows the edge's flag and will not reduce edge-initiated volume).

## Read and verify traces

### Preferred: RailQL (`railway o11y query` or MCP `railql-query`)

See [railql.md](railql.md) for syntax, time bounds, and cursors:

```bash
railway o11y query 'traces{service=api status=error}' --since 1h --json
railway o11y query 'spans{trace_id=4bf92f3577b34da6a3ce929d0e0e4736}' --since 2h --columns span_attributes,resource_attributes,events --json
railway o11y query 'spans{service=api kind=server} rollup histogram(duration) by name | p99' --since 1h --json
railway o11y query 'spans{service=api kind=client @db.system=*} rollup count by @db.system' --since 1h --json
```

### Dedicated CLI / non-RailQL MCP tools

```bash
railway trace list --since 30m --errors --json
railway trace list --all --filter '@http.route:/api/users @duration:>500' --json
railway trace get 4bf92f3577b34da6a3ce929d0e0e4736 --max-spans 2000 --json
```

- `railway trace list` uses `@key:value` syntax (`@status:error`, `@component:edge`, `@duration:>1000`, `@kind:client`), not RailQL.
- MCP `get-tracing-coverage` reports one service's own spans by kind, remote system (`db.system`, `messaging.system`, `rpc.system`, `http`), and instrumentation scope (excluding edge/proxy). Accounts without RailQL also expose `list-traces` and `get-trace`.

### Verification sequence

1. Send a request and capture the trace ID:
   ```bash
   curl -sI https://<domain>/ | grep -i x-railway-trace-id
   ```
2. Fetch the trace (`spans{trace_id=<id>}` or `railway trace get <id>`). Confirm `component=edge`/`proxy` (tracing enabled) and `component=service` (app exporting).
3. Run `get-tracing-coverage` (or the `spans{… kind=client @db.system=*}` RailQL query) after exercising DB/cache routes to confirm client spans arrive.

## Troubleshoot

- **No traces at all:** Confirm `railway trace status` / `get-tracing` shows enabled in the exact environment, the service has a public domain, and **Tracing** is on in Priority Boarding.
- **Edge spans only, no app spans:** Redeploy so `OTEL_*` variables land; verify no custom `OTEL_EXPORTER_OTLP_ENDPOINT` overrides injection; confirm SDK loads before app imports.
- **Server spans with no DB/client spans:** Driver unpatched (Node ESM missing `hook.mjs`, Prisma missing `@prisma/instrumentation`, Python missing `opentelemetry-bootstrap -a install`, Go unwrapped drivers, or `postgres.js`/`Bun.sql` needing manual spans).
- **App spans detached from edge traces (`has_edge=false`):** Enable W3C Trace Context propagation and ensure proxies/middleware do not strip `traceparent`.
- **SDK logs metrics/logs OTLP errors:** Set `OTEL_METRICS_EXPORTER=none` and `OTEL_LOGS_EXPORTER=none`.
- **Auto-instrumentation error:** Project lacks the **Tracing Auto Instrumentation** flag (off globally as of 2026-11-18); enable tracing without `--auto-instrument` and use the SDK.
- **Missing spans under load:** Exceeded 1,000 spans/replica/10s; trim noisy instrumentations or set `OTEL_TRACES_SAMPLER=traceidratio`.
- **`railway config plan` proposes removing `tracing` (`after: null`):** Upgrade the IaC SDK (`railway` `3.12.0+`, `railway-sdk` `0.3.0+`, Go `v0.3.0+`) and re-plan before applying.
