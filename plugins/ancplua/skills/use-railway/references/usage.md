# Usage and spending limits

Inspect billed Railway spend and configure compute or Railway Agent spending caps. Verified against Railway CLI `5.91.0` on 2026-12-18. Usage commands are **workspace-scoped** (`--workspace <ws>` from `railway whoami --json`), not service- or environment-scoped. For live CPU/memory/network telemetry, use [railql.md](railql.md).

## Read billed usage

```bash
railway usage --workspace <ws> --json
railway usage --workspace <ws> --period previous --json
railway usage --workspace <ws> --period 2026-12 --json
railway usage projects --workspace <ws> --limit 10 --json
railway usage projects --workspace <ws> --project <proj> --period current --json
```

- `--period` accepts `current`, `previous`, or `YYYY-MM` (valid on summaries and project breakdowns only; rejected on `limit` commands).
- `projects --project <proj>` returns a service-level breakdown and cannot be combined with `--limit`.
- Report returned billing-period dates alongside totals, distinguish actual spend from estimates (which may be unavailable and are not final invoices), keep missing values distinct from zero, and note that deleted resources still contribute to the period's total.

## Inspect and update spending limits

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

- **`--target workspace` vs `--target agent`:** `workspace` caps platform compute/resources (whole dollars only); `agent` caps Railway Agent usage only (accepts cents, and does not cap third-party provider bills).
- **Soft vs hard limits:** soft limits trigger email alerts; hard limits enforce a spending stop that can interrupt services. Omitted fields keep existing values, except setting an `agent` soft limit when no hard limit exists requires passing `--hard` as well.
- `limit remove` removes spending protection (confirm scope before passing `--yes`).
- Billing edits require workspace billing permission; project membership alone is insufficient.
