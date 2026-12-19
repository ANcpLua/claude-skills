# RailQL observability

Query an environment's metrics, runtime/build logs, HTTP requests, DNS queries, network flows, spans, and traces in one language. Available through both the **`railway o11y`** CLI (alias `railway observability`, checked against CLI `5.91.2` on 2026-12-19, Priority Boarding) and **Remote MCP** (`railql-schema`, `railql-validate`, `railql-query`, `get-observability-dashboard`, `update-observability-dashboard`).

## CLI and MCP surfaces

As of 2026-12-18 (`docs.railway.com/observability/log-filter-syntax.md`), Railway's legacy `@field:value` log filter syntax is deprecated in favor of RailQL (`railway o11y` in the terminal and RailQL on Observability / deployment tabs). Legacy filter syntax remains only in `railway logs --filter`, `railway trace list --filter`, legacy GraphQL `filter` arguments, HA database cluster logs, and sandbox network flows.

- **CLI (`railway o11y`):**
  ```bash
  railway o11y schema --project <proj> --environment <env> --json
  railway o11y check 'metric railway.cpu.time{service=api} | sum | rate' --json
  railway o11y query 'logs{service=api level=error}' --since 6h --json
  railway o11y query 'http{http_status>=500} rollup count by service' --since 1h --step 0 --json
  railway o11y query 'spans{trace_id=<trace-id>}' --columns span_id,parent_span_id,name,duration,span_attributes,events --json
  railway o11y query 'http{service=api http_status>=500}' --follow --json        # NDJSON stream; exits 1 on RAILQL_TAIL_LIMIT
  railway o11y query --file slow-routes.railql --since 24h --json
  ```
  Key flags on `o11y query` (alias `q`; requires CLI `5.78.0+`): `-p`/`--project` (requires `--environment`), `-e`/`--environment`, `-S`/`--since` (default `1h`; relative `30m`, `6h`, `7d` or ISO 8601), `-U`/`--until` (default now), `--step` (`30s`, `5m`, `1h`, or `0` for one total per series over the full range), `-n`/`--limit` (default 100, up to 5,000 on CLI / 500 on MCP), `--before <olderCursor>` / `--after <newerCursor>` (paging event streams), `--columns <csv>` (required to include JSON columns like `attributes`, `span_attributes`, `resource_attributes`, `events`), `-f`/`--follow` (live tail, capped at 5 concurrent streams per account), `-i`/`--interactive` (human TUI). There is no `--service` flag—filter inside the query (`{service=api}`). `o11y query --json` matches MCP `railql-query`'s JSON shape (`resultType`: `series`|`rows`|`scalar`).
- **Remote MCP:** When the Railway MCP tool list includes `railql-query`, use RailQL for all log, metric, HTTP, DNS, flow, span, and trace reads. Legacy MCP tools (`get-logs`, `get-service-metrics`, `http-*`, `list-traces`, `get-trace`) are not served to RailQL-enabled accounts and return a refusal containing the equivalent RailQL query.
- **Permissions and tokens:** `railql-query` / `o11y query` requires project Member role (logs can carry secrets) and a user/workspace token (`railway login` or `RAILWAY_API_TOKEN`; project-scoped `RAILWAY_TOKEN` cannot run RailQL queries). `schema` and `validate`/`check` require Viewer.

## Workflow

1. Run `o11y schema --json` (or `railql-schema`) once per environment to inspect actual metric names, labels, fields, and `retentionDays`.
2. Check unfamiliar queries with `o11y check` (or `railql-validate`); when diagnostics include `fix.query`, apply it and re-check.
3. Run with a focused time range (`--since`/`--until` or `startDate`/`endDate`) so spikes aren't averaged away. Note `W_RANGE_CLAMPED` if the requested start predates retention.

## Query grammar and kinds

```railql
http{service=api http_status>=500} rollup count by path over 5min | rate
```

A query has **source** + `{filter}` → optional **rollup** (`by` labels, `over` window) → optional `|` **stages**. Time range and step live in the command/tool parameters, not the query string.

| Kind | Examples | Add across replicas | Add across time | Default rollup |
| --- | --- | --- | --- | --- |
| `Counter` | `railway.cpu.time`, `railway.network.tx`, `rollup count` | yes | yes | `sum` |
| `UpDownCounter` | `railway.memory.usage`, `railway.volume.usage`, any `rate` | yes | no | `avg` |
| `Gauge` | `railway.cpu.limit`, `railway.memory.limit`, ratios, percentiles | no (`max`) | no | `last` |
| `Histogram` | `rollup histogram(F)`, OTel histograms | `merge` | `merge` | `merge` |

## Sources and built-in metrics

- **Event sources:** `logs`, `build_logs`, `http`, `dns`, `flows`, `spans`, `traces`.
  - **`traces`** emits one event per trace (`trace_id`, `root_service`, `root_name`, `root_path`, `status`, `duration`, `span_count`, `error_count`), but its `{filter}` uses **span** labels (`traces{service=api status=error}`, not `root_service=api`).
- **Built-in metrics (`metric <name>`):** `railway.cpu.time` (Counter, s; `| rate` = cores), `railway.cpu.limit` (Gauge, cores), `railway.memory.usage` (UpDownCounter, bytes), `railway.memory.limit` (Gauge, bytes), `railway.memory.byte_seconds` (Counter), `railway.network.{tx,rx}` & `railway.network.private.{tx,rx}` (Counter, bytes), `railway.volume.{usage,backup}` (UpDownCounter, bytes), `railway.volume.size` (Gauge, bytes).
- **Retention:** Metrics 90d; `logs`/`build_logs`/`http`/`spans`/`traces` follow workspace plan log retention; `dns`/`flows` up to 7d.

## Filters, rollups, and stages

- **Operators:** `=`/`!=` (wildcard `*`), `=~`/`!~` (case-insensitive wildcard), `:`/`:~` (literal substring, `*` is literal), `>`/`>=`/`<`/`<=` (numeric, optional unit like `2s`, `1MiB`), `=*`/`!=*` (present/absent). Negate with leading `-` (`-path:/health`); parenthesize mixed `AND`/`OR`.
- **Message search (`logs`, `build_logs`):** bare quoted string (`logs{service=api "connection refused"}`, case-insensitive). Include a narrowing label such as `service=` so the search does not scan every log line in the range.
- **Custom attributes (`@path`):** JSON log keys or span/resource attributes (`logs{service=api @user.plan=pro}`, `spans{@http.route="/users/:id"}`). Normalized log level is `level=error`, whereas `@level` reads raw JSON key `level`. On `http`, built-in fields use snake_case (`http_status`, `total_duration`) with camelCase aliases (`httpStatus`, `totalDuration`) also accepted; scope terms (`service`, `deployment`, `replica`) sit at top level (not inside `OR`/negation).
- **Rollup functions:** `count`, `sum(F)`, `avg(F)`, `min(F)`, `max(F)`, `first(F)`, `last(F)`, `count_distinct(F)`, `histogram(F)`. Group with `by L,…` (`without` belongs on a later stage, not a rollup). Window `over D` uses `ms`, `s`, `min`, `h`, `d` (`5min`, not `5m` — `m` is metres).
- **Stages:** `sum|avg|min|max [by|without …]`, `merge [by …]`, `p50..p99`, `quantile(q)`, `count_series [by …]`, `rate [per D]`, `cumsum`, `to UNIT` (`to GiB`, `to %`, `to min`). Wrap each operand in parentheses for arithmetic between queries (`((A) / (B)) | to %`); labels on one side must be a subset of the other.

## Translating legacy tools and recipes

| Need / old tool | RailQL query |
| --- | --- |
| Runtime / build logs (`get-logs`) | `logs{service=api level=error}` / `build_logs{deployment=<id>}` |
| CPU cores / memory peak (`get-service-metrics`) | `metric railway.cpu.time{service=api} \| sum \| rate` / `metric railway.memory.usage{service=api} rollup max` |
| Memory % per replica | `((metric railway.memory.usage{service=api}) / (metric railway.memory.limit{service=api})) \| to %` |
| HTTP 5xx error rate (`http-error-rate`) | `((http{service=api http_status>=500} rollup count) / (http{service=api} rollup count)) \| to %` |
| HTTP p95 / slowest span p99 | `http{service=api} rollup histogram(total_duration) by path \| p95` / `spans{service=api kind=server} rollup histogram(duration) by name \| p99` |
| Failing traces / single trace (`list-traces`, `get-trace`) | `traces{service=api status=error}` / `spans{trace_id=<32-hex>}` (pass `--columns` for `span_attributes,events`) |
| Totals / ranking (`--step 0` / `stepSeconds: 0`) | `metric railway.network.tx \| sum by service` / `logs{level=error} rollup count by service` |

## Observability dashboard panels (MCP)

1. Read `get-observability-dashboard` to get current blocks and `revision`.
2. Validate every new/changed query with `railql-validate`. Visualizations: `line`, `stackedLine`, `bar`, `stackedBar`, `number` (series); `heatmap`, `histogram` (Histogram); `rows` (event stream); `waterfall` (`spans{trace_id=…}`).
3. Call `update-observability-dashboard` with `revision` and the **full** list of kept + new blocks (12-column grid; blocks 3–12 wide, 2–12 tall, no overlap, unique names). Omitting an existing block deletes it and its monitors and prompts for MCP confirmation.

## Diagnostics quick guide

- **Syntax / semantic (`E_*`):** apply `fix.query` when returned (verify `@`-prefix suggestions match real custom attributes). Common fixes: `E_SUM_OF_GAUGE` → `max`; `E_WITHOUT_ON_ROLLUP` → move `without` to a `| sum without …` stage; `E_WINDOW_ON_STAGE` → move `over` onto `rollup`; `E_LABELS_INCOMPATIBLE` → align `by` labels before binary arithmetic.
- **Scale / range:** `E_SERIES_LIMIT` / `E_QUERY_TIMEOUT` → filter or group by fewer labels; `E_RANGE_BEFORE_RETENTION` → move range inside `retentionDays`; `E_OVERLOADED` / `E_RATE_LIMITED` → retry briefly.
- **Warnings (`W_*`):** `W_AGGREGATE_OF_EXTRACTION` → `| merge | p99` instead of averaging percentiles; `W_LITERAL_WILDCARD` → use `=` instead of `:` for `*`.
