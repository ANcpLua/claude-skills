# Feature Flags and Usage Limits

Snapshot checked on 2026-12-18 against Railway CLI `5.91.0`, `railwayapp/railway-skills` (`a4064f2`), and `docs.railway.com`.

---

## Feature flags (Signals)

Railway feature flags are typed (`bool`, `string`, `number`, `json`) registry values scoped to a **project** (`project:<id>`) or **workspace** (`workspace:<id>`), with a default value and optional targeting rules. They are distinct from per-environment variables (`railway variable`) and account-level Priority Boarding toggles.

### Remote MCP (defaults and CRUD)

Pass explicit `projectId` (from a Railway URL or `railway status --json`):

| Tool | Role | Purpose |
| --- | --- | --- |
| `list-feature-flags` | viewer | Lists project flags (and read-only workspace flags when present) |
| `get-feature-flag` | viewer | Inspects one flag (`scope`: `project` or `workspace`) |
| `set-feature-flag` | admin | Creates a flag or updates its default |
| `delete-feature-flag` | admin | Deletes a project-scoped flag |

For targeting rules and percentage rollouts, use the CLI below (or GraphQL `signalRuleSet`).

### Railway CLI (`railway flag` / `railway flags`)

Target projects with `--scope project:<project-id>` (`--project` is not an option on `flag`; omitted scope falls back to the linked project or `RAILWAY_TOKEN`).

```bash
railway flag list --scope project:<project-id> --json
railway flag list --scope project:<project-id> --full
railway flag set checkout-v2 true --scope project:<project-id>
railway flag set theme blue --type string --scope project:<project-id>
railway flag set checkout-v2 true --scope project:<project-id> --when 'plan == "enterprise"' --rule-id enterprise
railway flag set checkout-v2 true --scope project:<project-id> --when 'bucket(key) < 0.25' --rule-id rollout-25
railway flag unset checkout-v2 --scope project:<project-id> --rule-id enterprise
railway flag delete checkout-v2 --scope project:<project-id>
```

- `set` updates the default unless `--when` is passed. Rules accept a CEL expression subset or raw JSON; `bucket(key)` provides deterministic percentage rollouts keyed on `targetingKey`.
- Use a stable `--rule-id` when updating a rule and read back with `flag list --full --json`.
- Types (`bool|string|number|json`) are inferred unless `--type` is specified. `--force` changes a flag's type and **clears its existing rules**—use only when intentional.
- CLI mutations target project flags; workspace flags are read-only in project settings.

### GraphQL fallback (`railway api`)

Queries/mutations: `signals`, `signalCreate`, `signalDefaultSet`, `signalRuleSet`, `signalDelete` with `owner: "project:<projectId>"` or `"workspace:<workspaceId>"`:

```bash
railway api \
  'query projectSignals($owner: String!) {
    signals(owner: $owner) { name type default rules version }
  }' \
  --variables '{"owner":"project:<projectId>"}'
```

### Runtime reads (TypeScript SDK)

Apps read one scope per client instance (`projectId` or `workspaceId`):

```ts
import { flags } from "railway";

await flags.init({ scope: { projectId: process.env.RAILWAY_PROJECT_ID! } });

const enabled = flags.getBoolean("checkout-v2", {
  targetingKey: userId,
  attributes: { plan: "enterprise" },
});
```

---

## Usage and spending limits (`railway usage`)

Usage commands are **workspace-scoped** (`--workspace <ws>` from `railway whoami --json`), not service- or environment-scoped. For live CPU/memory/network telemetry, use [railql.md](railql.md) or `railway metrics` in [deploy-and-operate.md](deploy-and-operate.md).

### Read billed usage

```bash
railway usage --workspace <ws> --json
railway usage --workspace <ws> --period previous --json
railway usage --workspace <ws> --period 2026-12 --json
railway usage projects --workspace <ws> --limit 10 --json
railway usage projects --workspace <ws> --project <proj> --period current --json
```

- `--period` accepts `current`, `previous`, or `YYYY-MM` (valid on summaries and project breakdowns only; rejected on `limit` commands).
- `projects --project <proj>` returns a service-level breakdown and cannot be combined with `--limit`.
- Report the returned billing-period dates alongside totals, distinguish current spend from end-of-period estimates (which may be unavailable and are not final invoices), keep missing values distinct from zero, and note that deleted resources still contribute to the period's total.

### Inspect and update spending limits

```bash
railway usage limit status --workspace <ws> --json                           # both targets
railway usage limit status --workspace <ws> --target workspace --json
railway usage limit status --workspace <ws> --target agent --json

railway usage limit set --workspace <ws> --target workspace --soft 75 --hard 125 --json
railway usage limit set --workspace <ws> --target agent --soft 7.50 --hard 20 --json

# Workspace compute target only
railway usage limit update --workspace <ws> --soft 75 --json
railway usage limit remove --workspace <ws> --yes --json
```

- **Read current limits before editing** and read back `limit status` for the same workspace and target afterward.
- **`--target workspace` vs `--target agent`:** `workspace` caps platform compute/resources (whole dollars only); `agent` caps Railway Agent usage only (accepts cents, and does not cap Cloud Agent VM compute or third-party model bills).
- **Soft vs hard limits:** Soft limits trigger email alerts; hard limits enforce a spending stop that can interrupt services. Omitted fields keep existing values, except setting an `agent` soft limit when no hard limit exists requires passing `--hard` as well.
- `limit remove` removes spending protection (confirm scope before passing `--yes`).
- Billing edits require workspace billing permission; project membership alone is insufficient.
