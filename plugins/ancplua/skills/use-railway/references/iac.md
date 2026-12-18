# Infrastructure as Code

Snapshot checked on 2026-12-18 against Railway CLI `5.91.0`, `railwayapp/railway-skills` (`a4064f2`), and `docs.railway.com/infrastructure-as-code`.

Railway Infrastructure as Code (IaC) manages project and environment state from a single authoring file in source control: `.railway/railway.ts` (GA), `.railway/railway.py` (beta), or `.railway/railway.go` (beta).

Legacy Config as Code (`railway.json` / `railway.toml`) was deprecated and stopped being read on **2026-12-01**. Keep new and active configuration in IaC and migrate any remaining legacy files with `railway config migrate`.

## Language and SDK setup

Keep a single authoring file at the project root so the CLI has one unambiguous graph to evaluate:

```text
.railway/railway.ts   # npm install railway
.railway/railway.py   # pip install railway-sdk (or .railway/requirements.txt)
.railway/railway.go   # go get github.com/railwayapp/railway-go-sdk (or .railway/go.mod)
```

- **Preserve the existing language:** Keep an existing `.railway/railway.{ts,py,go}` as-is rather than switching languages to match an app's runtime.
- **Fresh project defaults to TypeScript:** `config init` and `config pull` have no language flag and detect the language from an existing file. To import a fresh project into Python or Go, create an empty `.railway/railway.py` or `.railway/railway.go` first, then run `railway config pull`.
- **Link context:** `config` subcommands walk up from the current directory to find `.railway/railway.*` (`--file <path>` overrides) and use the linked project/environment (`railway status --json` or `railway link --project <id> --environment <env>`).

## Core authoring principles

1. Express Railway product intent with DSL helpers (`service`, `postgres`, `redis`, `mysql`, `mongo`, `bucket`, `volume`, `group`, `github`, `image`, `fn`) rather than Backboard internals (`EnvironmentConfigPatch`, `ServiceInstance`, `customDomains`, `multiRegionConfig`).
2. Keep Railway UUIDs, generated `*.up.railway.app` domains, and plaintext secrets out of source control.
3. Wire cross-service values via references (`db.env.DATABASE_URL`, `api.env.RAILWAY_PRIVATE_DOMAIN`) and retain remote secrets with `preserve()`.
4. Omit platform defaults unless explicitly requested.
5. Run `railway config plan` after every edit; run `railway config apply` (and especially `--yes` / `--confirm-destructive`) only after reviewing the exact plan within authorized scope.

## Authoring example (TypeScript)

```ts
import {
  bucket,
  defineRailway,
  github,
  group,
  image,
  postgres,
  preserve,
  project,
  service,
  volume,
} from "railway/iac";

export default defineRailway(() => {
  const db = postgres("postgres");

  const api = service("api", {
    source: github("owner/repo", { branch: "main" }),
    build: "bun run build",
    preDeploy: "bun run db:migrate",
    start: "bun run start",
    env: {
      DATABASE_URL: db.env.DATABASE_URL,
      INTERNAL_TOKEN: preserve(),
    },
    domains: ["api.example.com"],
    replicas: { "us-west2": 2, "europe-west4": 1 }, // or a single integer
    volumeMounts: { "/data": volume("uploads", { sizeMB: 4096 }) },
    tracing: { enabled: true }, // needs CLI 5.63.0+ and railway 3.12.0+
  });

  const worker = service("worker", {
    source: image("ghcr.io/acme/worker:latest"),
    env: {
      API_HOST: api.env.RAILWAY_PRIVATE_DOMAIN,
      API_TOKEN: api.env.INTERNAL_TOKEN,
    },
  });

  const media = bucket("media", { region: "iad" });
  const backend = group("Backend", [api, worker, db]);

  return project("my-app", { resources: [db, api, worker, media, backend] });
});
```

**`tracing` SDK gate:** `tracing: { enabled: true }` requires CLI `5.63.0+` and SDK `railway` `3.12.0+` / `railway-sdk` `0.3.0+` / Go SDK `v0.3.0+`. An older SDK drops `tracing` before CLI evaluation, making `railway config plan` propose removing tracing (`after: null`, `deployEffect: deploy`). Upgrade the SDK and re-plan rather than applying an unintended removal. Omit `autoInstrumentation` (currently off globally; see [tracing.md](tracing.md)).

## Initialize, import, plan, and apply

```bash
# Init or import from the linked project
railway config init                              # TS default; preserves existing language
railway config pull                              # imports project using preserve() for variables
railway config pull --omit-preserved-variables   # smaller import omitting unknown vars
railway config pull --include-variables          # inlines non-sealed vars (sensitive; sealed stay preserve())
railway config pull --json                       # print graph without writing files

# Plan (read-only)
railway config plan
railway config plan --json
railway config plan --verbose
railway config plan --detailed-exit-code         # 0 = clean, 2 = pending changes, other = error
railway config plan --show-values                # reveals redacted secret diffs (only when approved)

# Apply
railway config apply
railway config apply --yes
railway config apply --yes --confirm-destructive --json
```

- `railway config pull` produces a no-change baseline when re-planned; inspect any diff before applying.
- `apply` checks environment etag freshness and rejects concurrent drift. Destructive changes in non-interactive runs require both `--yes` (or `--json`) and `--confirm-destructive`.
- `railway config partials` manages named partial configs for multi-service / monorepo ownership boundaries.

## Saved plans in CI

Save an evaluated plan artifact and apply that exact change set without re-evaluating authoring code:

```bash
railway config plan --out railway-plan.json
railway config apply --plan railway-plan.json --yes
```

- Store the plan file **outside `.railway/`** because `.railway/`'s source tree hash is pinned inside the artifact.
- `apply --plan` rejects stale source trees or remote state changes rather than silently recomputing. Keep CLI version and checkout consistent across CI jobs; treat saved plan files as potentially secret-bearing.
- Maintained GitHub Action: [railwayapp/config](https://github.com/railwayapp/config).

## Migrate legacy `railway.json` / `railway.toml`

Use CLI `5.49.1+` (earlier versions could drop `preDeployCommand` during TypeScript migration):

```bash
# 1. Dry-run from repo root (writes nothing)
railway config migrate
railway config migrate --service api
railway config migrate --lang py                 # or --lang go

# 2. Write IaC and clear remote Railway Config File paths (does NOT run config apply)
railway config migrate --apply
railway config migrate --apply --delete-files
```

- Python and Go migrations emit build/start/healthcheck fields only; manually verify and port `preDeploy`, replicas, healthcheck timeouts, and environment overrides in any language.
- If an authoring file already exists, merge the dry-run output into it instead of overwriting with `--force`.
- Run `railway config plan` after migration to verify no unexpected removals, and check that no stale `configAsCode` paths remain attached to services.

## Pre-apply checklist and troubleshooting

Check before applying:
- Plan shows only intended additions/changes/destroys (no surprise `tracing` removal or secret placeholder replacement).
- Existing Railway-managed vars are omitted or kept with `preserve()`; no UUIDs or generated domains committed.

Common issues:
- **Service managed by legacy Config as Code:** Deleting `railway.json`/`railway.toml` does not clear the remote config-file setting; run `railway config migrate --apply` or clear the config file path via `railway environment edit`.
- **Stale plan error:** Re-run `railway config plan`, review the fresh diff, then apply.
- **Missing SDK package:** Install the SDK matching the existing `.railway/railway.*` file rather than switching languages.
- **Destructive apply blocked:** Verify exact destructive targets in the plan before adding `--confirm-destructive`.
