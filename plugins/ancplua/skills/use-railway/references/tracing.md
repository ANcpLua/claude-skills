# Tracing (`.NET 11` and `Bun` / Functions)

Snapshot checked on 2026-12-19 against Railway CLI `5.91.2`, `railwayapp/railway-skills` (`a4064f2`), and `docs.railway.com/observability/tracing.md`. Tracing is a preview feature requiring **Tracing** in Priority Boarding. For languages beyond `.NET` and `Bun`, fetch `https://docs.railway.com/observability/tracing/<lang>.md` (`nodejs`, `python`, `go`, `rust`, `java`, `ruby`, `php`, `deno`).

## Edge spans vs. SDK-only service spans

- **Edge and proxy spans (automatic on public domains):** Railway's edge records server spans, forwards W3C `traceparent`, and stamps `x-railway-trace-id` on responses. Private-only services do not get edge spans; their SDK spans join propagated traces.
- **Service spans require an OpenTelemetry SDK:** as of 2026-11-18, eBPF automatic instrumentation (OBI) sits behind the project-level **Tracing Auto Instrumentation** flag, which is off globally. Passing `autoInstrumentationEnabled: true`, `railway trace enable --auto-instrument`, or IaC `autoInstrumentation: true` errors without that flag.

## Enable tracing (per service, per environment)

`tracingEnabled` is set per service instance (per service **and** per environment; enabling `production` does not enable `staging`). Edge spans start within seconds; `OTEL_*` variables below land on the **next deploy** (`railway redeploy --service <svc> --yes`).

- **Remote MCP:** `get-tracing` and `set-service-tracing` (`projectId`, explicit `environmentId`, `tracingEnabled` only).
- **CLI (`RAILWAY_TOKEN` is read-only; mutating requires user/workspace auth):**
  ```bash
  railway trace status --all --json
  railway trace enable --service <svc> --environment <env>
  railway trace enable --all --environment staging
  railway trace disable --service <svc> --environment <env>
  ```
- **IaC (`tracing` block):** `tracing: { enabled: true }` on `service()` / `fn()` requires **both** CLI `5.63.0+` and SDK `railway` `3.12.0+` (an older SDK strips `tracing`, causing `railway config plan` to propose `after: null` / `deployEffect: deploy`). See [iac.md](iac.md).

## Injected `OTEL_*` variables and rules

On the next deploy after enabling tracing, Railway injects:

| Variable | Value |
| --- | --- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Host-local OTLP receiver |
| `OTEL_EXPORTER_OTLP_PROTOCOL` | `http/protobuf` |
| `OTEL_EXPORTER_OTLP_HEADERS` | Receiver auth header |
| `OTEL_SERVICE_NAME` | Railway service name |
| `OTEL_SERVICE_VERSION` | Commit SHA (or deployment ID for image/CLI deploys) |

- **Traces-only receiver:** set `OTEL_METRICS_EXPORTER=none` and `OTEL_LOGS_EXPORTER=none` (`railway variable set ... --skip-deploys`) so SDKs do not log metrics/logs export errors.
- **Custom collector precedence:** setting `OTEL_EXPORTER_OTLP_ENDPOINT` or `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` (for example, pointing at a sibling `nami` service on `http://${{nami.RAILWAY_PRIVATE_DOMAIN}}:4318`) suppresses all five Railway-injected variables; edge spans still appear in Railway Traces, while app telemetry goes to your custom collector.
- **Three instrumentation layers:** (1) inbound work (HTTP/gRPC handlers, queue/cron roots continuing `traceparent`), (2) I/O (`CLIENT` spans for DB/cache/HTTP/queue drivers), (3) logical units (`INTERNAL` spans for multi-call workflows; keep out of tight loops, low-cardinality names, set `ERROR` status on failure, no secrets/PII).

## Stack-specific notes

### `.NET 11` / ASP.NET Core / NativeAOT

- Standard OpenTelemetry .NET SDK reads all five `OTEL_*` variables automatically and propagates W3C `traceparent` by default. Confirm driver packages (`Npgsql.OpenTelemetry`, `OpenTelemetry.Instrumentation.SqlClient`, `OpenTelemetry.Instrumentation.Http`, `OpenTelemetry.Instrumentation.AspNetCore`) are registered so DB/client spans appear under server spans.
- When exporting to a sibling `nami` collector instead of Railway's traces-only receiver, `Nami.Instrumentation` (`<PackageReference Include="Nami.Instrumentation" />`) exports traces, metrics, `ILogger` records, and `UnhandledException` logs automatically over `OTEL_EXPORTER_OTLP_ENDPOINT` (with `OTEL_EXPORTER_OTLP_HEADERS=x-otlp-api-key=${{nami.NAMI_INGEST_KEY}}`).

### `Bun` and Railway Functions (`ghcr.io/railwayapp/function-bun:*`)

Railway Functions are single-file TypeScript services whose bare imports run `bun install` on every cold start. Bun has no built-in auto-patching for `Bun.serve`, `fetch`, `Bun.sql`, or `Bun.redis`.

1. Enable tracing for the function in its target environment and set `OTEL_METRICS_EXPORTER=none`, `OTEL_LOGS_EXPORTER=none` with `--skip-deploys`.
2. Read live source via MCP `get-function-source-code` (or `railway functions pull`).
3. Pin imports with `pkg@version` (`@opentelemetry/sdk-node@0.222.0`, `@opentelemetry/api@1`, `hono@4`, `@hono/otel@1`), initialize `new NodeSDK()` + `sdk.start()` + `SIGTERM` shutdown at file top, and wrap requests with `httpInstrumentationMiddleware()` (Hono) or manual `propagation.extract` / `SpanKind.SERVER` (`Bun.serve`). Inject `traceparent` on outbound `fetch` with `propagation.inject`. Cron/script functions call `await sdk.shutdown()` before exit.
4. Deploy with `update-function-source-code` or `railway functions push --path <file>`.

## Sampling, limits, and reading traces

- **Sampling & rate limit:** Railway's edge traces 100% of client requests (incoming `traceparent` sampled flag overrides; force one request with `curl -H "traceparent: 00-<32-hex>-<16-hex>-01"`). Each replica caps at **1,000 spans per 10 seconds**—under load, trim noisy instrumentations or set `OTEL_TRACES_SAMPLER=traceidratio` + `OTEL_TRACES_SAMPLER_ARG=<fraction>` (`parentbased_*` follows the edge's flag).
- **Prefer RailQL ([railql.md](railql.md)):**
  ```bash
  railway o11y query 'traces{service=api status=error}' --since 1h --json
  railway o11y query 'spans{trace_id=<32-hex>}' --since 2h --columns span_attributes,resource_attributes,events --json
  railway o11y query 'spans{service=api kind=client @db.system=*} rollup count by @db.system' --since 1h --json
  ```
- **Dedicated CLI / coverage check:** `railway trace list --since 30m --errors --json`, `railway trace get <trace-id> --max-spans 2000 --json`, MCP `get-tracing-coverage`.
- **Verify:** `curl -sI https://<domain>/ | grep -i x-railway-trace-id`, fetch that trace (expect `edge`, `proxy`, and `service` components), and confirm DB/client spans via `get-tracing-coverage` or RailQL.

## Troubleshoot

- **Edge spans only:** redeploy so `OTEL_*` variables land; verify no custom `OTEL_EXPORTER_OTLP_ENDPOINT` suppresses injection.
- **Detached app traces (`has_edge=false`):** confirm W3C `traceparent` propagation and that proxies do not strip `traceparent`.
- **SDK logs OTLP metrics/logs errors:** set `OTEL_METRICS_EXPORTER=none` and `OTEL_LOGS_EXPORTER=none`.
- **Auto-instrumentation error:** eBPF OBI is off globally (as of 2026-11-18); enable tracing alone and use the SDK.
- **`railway config plan` proposes removing `tracing`:** upgrade `railway` TS IaC SDK to `3.12.0+` and re-plan.
