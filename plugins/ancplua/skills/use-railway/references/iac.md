# Infrastructure as Code (`.railway/railway.ts`)

Snapshot checked on 2026-12-19 against Railway CLI `5.91.2`, `docs.railway.com/infrastructure-as-code.md`, `docs.railway.com/infrastructure-as-code/reference.md`, and Railway Changelog `#0321` (published 2026-12-18). Railway IaC manages project/environment state in `.railway/railway.ts` (GA; Python/Go beta). Legacy `railway.json` and `railway.toml` stopped being read on **2026-12-01**—if an older repo still carries them, fetch `https://docs.railway.com/config-as-code.md` or run `railway config migrate`.

## Setup and conventions

- Keep a single authoring file (`.railway/railway.ts`, package `railway`) so the CLI has one unambiguous graph to evaluate.
- `config` subcommands walk up from cwd for `.railway/railway.*` (`--file <path>` overrides) and operate on the linked project/environment (`railway status --json` or `railway link --project <id> --environment <env>`).
- Author product intent with DSL helpers (`service`, `postgres`, `bucket`, `volume`, `group`, `github`, `image`, `fn`) instead of Backboard internals (`EnvironmentConfigPatch`, `customDomains`, `multiRegionConfig`).
- Keep Railway UUIDs, generated `*.up.railway.app` domains, and plaintext secrets out of source; wire cross-service values via `db.env.DATABASE_URL` / `api.env.RAILWAY_PRIVATE_DOMAIN` and retain remote secrets with `preserve()`.

## Authoring example

```ts
import {
  defineRailway,
  github,
  image,
  postgres,
  preserve,
  project,
  service,
  volume,
} from "railway/iac";

export default defineRailway(() => {
  const db = postgres("postgres");
  const data = volume("nami-data", { region: "europe-west4-drams3a", sizeMB: 10000 });

  const nami = service("nami", {
    source: image("ghcr.io/ancplua/nami:latest"),
    deploy: { healthcheckPath: "/health", healthcheckTimeout: 300, overlapSeconds: 0, drainingSeconds: 60 },
    volumeMounts: { "/data": data },
    env: {
      PORT: "5100",
      NAMI_BIND_ADDRESS: "::",
      NAMI_DATA_PATH: "/data/nami.duckdb",
      RAILWAY_RUN_UID: "0",
      NAMI_OTLP_AUTH_MODE: "ApiKey",
      NAMI_INGEST_KEY: preserve(),
      NAMI_READ_KEY: preserve(),
      NAMI_OTLP_PROJECT_KEYS: preserve(),
    },
  });

  const api = service("api", {
    source: github("owner/repo", { branch: "main" }),
    build: { builder: "DOCKERFILE", dockerfilePath: "src/Api/Dockerfile" },
    domains: ["api.example.com"],
    replicas: { "us-west2": 2, "europe-west4": 1 },
    tracing: { enabled: true }, // requires CLI 5.63.0+ and railway SDK 3.12.0+
    env: {
      DATABASE_URL: db.env.DATABASE_URL,
      OTEL_EXPORTER_OTLP_ENDPOINT: `http://${nami.env.RAILWAY_PRIVATE_DOMAIN}:4318`,
    },
  });

  return project("my-app", { resources: [db, nami, api] });
});
```

**`tracing` SDK gate:** `tracing: { enabled: true }` requires CLI `5.63.0+` and `railway` `3.12.0+`. An older SDK drops `tracing` before planning, causing `railway config plan` to propose `after: null` (`deployEffect: deploy`)—upgrade the SDK and re-plan rather than applying an unintended removal. Omit `autoInstrumentation` (off globally; see [tracing.md](tracing.md)).

### Bucket CORS and lifecycle rules in IaC

On `bucket(...)` (applied per target environment), set `corsRules` and `expiryRules` (from `https://docs.railway.com/infrastructure-as-code/reference.md`, checked 2026-12-19):

```ts
const uploads = bucket("uploads", {
  region: "iad",
  corsRules: [{ origins: ["https://app.example.com"], methods: ["GET", "PUT"], maxAgeSeconds: 3600 }],
  expiryRules: [{ prefix: "tmp/", days: 7 }],
});
```

- A stated list replaces that bucket instance's rules of that kind; `[]` removes them; omitting the field leaves existing rules untouched.
- Removing a `bucket(...)` from `.railway/railway.ts` emits a plan warning rather than deleting it, and bucket regions cannot be changed after creation. Check `infrastructure-as-code/reference.md` for full field schemas and current `railway` SDK package requirements.

## Init, pull, plan, apply, and saved CI plans

```bash
# Init / import from linked project
railway config init
railway config pull                              # imports using preserve() for remote vars
railway config pull --omit-preserved-variables
railway config pull --json                       # inspect graph without writing files

# Plan (read-only)
railway config plan
railway config plan --json
railway config plan --detailed-exit-code         # 0 = clean, 2 = pending changes, other = error
railway config plan --show-values                # reveals redacted secret diffs (only when approved)

# Apply (review plan first; destructive non-interactive runs require --confirm-destructive)
railway config apply
railway config apply --yes
railway config apply --yes --confirm-destructive --json

# Saved plans in CI (store plan file outside .railway/ because .railway/ tree hash is pinned)
railway config plan --out railway-plan.json
railway config apply --plan railway-plan.json --yes
```

- **HA clusters, alerts, and backup schedules (Changelog `#0321`, published 2026-12-18):** `railway config` preserves HA database clusters on `pull`/`plan` (no longer proposing member image swaps or dropping non-root nodes), reads and converges database volume alerts, and plans backup schedule removals.
- **Error output (CLI `5.90.3+`, checked against `5.91.2`):** `railway config plan` and `railway config apply` write errors to `stderr` rather than mixing them into `stdout`.
- `railway config partials` manages named partial configs (`export const partial = "nami";`) for multi-service / monorepo ownership boundaries.
- `apply --plan` rejects stale source trees or remote etag drift instead of silently recomputing; treat saved plan artifacts as potentially secret-bearing. Maintained GitHub Action: `railwayapp/config`.
- If a service was previously managed by legacy Config as Code, deleting `railway.json`/`railway.toml` alone does not clear the remote config-file path; run `railway config migrate --apply` or clear the path via `railway environment edit`.
