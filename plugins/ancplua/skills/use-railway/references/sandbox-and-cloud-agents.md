# Sandboxes and Cloud Agents

Snapshot checked on 2026-12-18 against Railway CLI `5.91.0`, `railwayapp/railway-skills` (`a4064f2`), and `docs.railway.com`.

- Use **Sandboxes (`railway sandbox`)** for ephemeral remote Linux containers, cached remote builds, forks, and disk checkpoints.
- Use **Cloud Agents (`railway ca` / `railway code`)** for persistent coding-harness VMs (`--claude`, `--codex`, `--grok`, `--railway`) and desktop SSH setups.
- Use **`railway agent`** for Railway Agent chat/investigations.

## Priority Boarding gates

Both features are experimental and require account-level enablement in [Priority Boarding](https://railway.com/account/feature-flags): **Sandboxes** (`PROJECT_SANDBOXES`) and **Cloud Agents**. These are account flags, unrelated to project feature flags (`railway flag`). When the API returns a feature-availability error, stop and ask the user to enable the feature in Priority Boarding instead of retrying.

---

## Sandboxes (`railway sandbox`)

Sandboxes attach to a project + environment (no service link required). Pass `--project` and `--environment` when unlinked. Every command emits an experimental warning on stderr; that warning is informational, not an error.

### Create, SSH, exec, and port-forward

```bash
# Create (sets the active sandbox for subsequent commands)
railway sandbox create --json
railway sandbox create --variable DB_URL=postgres.DATABASE_URL --env-file .env --json
railway sandbox create --private-network --idle-timeout-minutes 60 --json

# SSH (interactive or single command)
railway sandbox ssh
railway sandbox ssh --id <sandbox-id> --session <name> -- ls -la

# Exec (one-off or detached durable session)
railway sandbox exec -- npm test
railway sandbox exec --id <sandbox-id> --timeout 120 -- ./integration.sh
railway sandbox exec --detach -- npm run build              # prints durable session name
railway sandbox exec --session <name> --resume-from-last-read

# Port forwarding (auto-reconnects while RUNNING)
railway sandbox forward 3000                                # localhost:3000 -> sandbox:3000
railway sandbox forward 8080:3000 5432 --strict             # fail if local port busy
```

- `--variable` resolves Railway references server-side (`postgres.DATABASE_URL` or `${{postgres.DATABASE_URL}}`) and overrides `--env-file`.
- Pass `--private-network` when the sandbox needs internal hosts such as `postgres.railway.internal` (public egress is the default).
- `exec --timeout <sec>` exits **`124`** (GNU timeout) when the client deadline expires—treat 124 as timeout, not test failure, and rerun with a larger timeout or `--detach`.
- If durable sessions are unavailable on a sandbox, the CLI warns and runs attached.

### Templates, forks, and checkpoints

Pick the state mechanism that fits reuse scope:

| Mechanism | Scope | Best for |
| --- | --- | --- |
| **Template** | Local CLI store (snapshot cached server-side) | Deterministic shell build recipes on the same machine |
| **Fork** | Live copy of a running sandbox | Branching from an active sandbox right now |
| **Checkpoint** | Server-side, environment-scoped named disk snapshot | Interactive setup reused across machines or later sessions |

```bash
# Remote template build (each -c step runs in order, 10-min limit per step)
railway sandbox template build --name ci -c 'bun install' -c 'bun run build' --wait
railway sandbox template list --json
railway sandbox template status ci --json
railway sandbox create --template ci

# Fork (becomes the active sandbox)
railway sandbox fork <sandbox-id> --variable FOO=bar --private-network

# Checkpoints (synchronous capture; honors RAILWAY_HTTP_TIMEOUT for large disks)
railway sandbox checkpoint list --json
railway sandbox checkpoint create my-setup --id <sandbox-id> --json
railway sandbox create --checkpoint my-setup --private-network
railway sandbox checkpoint rename my-setup my-setup-v2
railway sandbox checkpoint delete my-setup-v2
```

- Neither **forks** nor **checkpoints** preserve variables or `--private-network`; re-pass `--variable`, `--env-file`, and `--private-network` on create/fork.
- `--checkpoint` and `--template` are mutually exclusive.
- Reusing a checkpoint name overwrites the prior snapshot without prompting; check `checkpoint list` first. 64-character hex names are reserved for template hashes.

### List and teardown

```bash
railway sandbox list --json                                 # refreshes local ID cache
railway sandbox list --all --json                           # includes destroyed sandboxes
railway sandbox destroy [<sandbox-id>]                      # defaults to active sandbox
```

Destroy task sandboxes explicitly when done rather than relying on idle timeout.

---

## Cloud Agents (`railway ca` / `railway code`)

### Target resolution and lifecycle

A directory's `railway link` takes precedence over the saved default project (`railway ca setup --show`); pass explicit `--project` and `--environment` on creation to avoid stale-link surprises.

```bash
railway ca setup --show                                     # inspect saved defaults (--reset clears)
railway ca list --json                                      # user's agents across projects
railway ca list --project <proj> --environment <env> --all --json  # all members (needs --environment)

railway ca create my-agent --project <proj> --environment <env> --env-file .env.agent --json
railway ca start --claude --project <proj> --environment <env>     # --codex | --claude | --grok | --railway
railway ca ssh my-agent
railway ca ssh my-agent -- bash -lc 'git status'

railway ca wake my-agent
railway ca sleep my-agent                                   # stops compute, retains disk
railway ca delete my-agent                                  # removes VM and disk
```

- `--codex`, `--claude`, and `--grok` forward or mint local harness auth; `--railway` launches Railway's own agent using on-VM credentials without local sign-in (best for unattended runs).
- `--no-wait` on `create`/`wake` returns once requested, not when ready—poll `railway ca list --json` before reporting ready.
- `sleep --all` pauses every running agent of the user unless narrowed by `--environment`.
- Bare `railway ca` and `railway code` launch interactive TUIs; use the explicit subcommands above in automation.

### Credential boundary inside a Cloud Agent VM

Every Cloud Agent VM ships the `railway` CLI, `gh`, and the Railway MCP server:
- **Remote MCP** is authenticated in every session.
- **The `railway` CLI** is authenticated **only** inside SSH terminal sessions (`railway ca ssh`, `railway code`, desktop SSH), which inject the user token.
- In a **dashboard chat session**, the `railway` CLI carries no credentials by design: stay on Remote MCP tools and skip `railway` / `railway api` / `railway login` / `railway link`.

### Desktop SSH setup and async tasks (`railway ca task`)

```bash
railway ca desktop --claude --agent my-agent --dry-run      # preview
railway ca desktop --claude --agent my-agent --dir /app/api # --codex also supported; both may be combined
railway ca desktop --claude --agent my-agent --remove       # removes local desktop/SSH config only (keeps VM)

# Async background tasks (CLI, MCP run/check/respond/cancel-cloud-agent-task, or GraphQL cloudAgentTaskDispatch)
railway ca task run "Fix failing tests in api/" --repo acme/api --watch
railway ca task status <task-id> --watch                    # states: PENDING|RUNNING|AWAITING_INPUT|COMPLETED|FAILED|CANCELLED
railway ca task run "Add a changelog note" --reply-to <task-id>
railway ca task respond <task-id> allow                     # approve when AWAITING_INPUT (--interactive enables questions)
```

Restart the desktop app after setup. Desktop SSH cannot wake a sleeping VM through the relay—run `railway ca wake <name>` first. `railway code` also connects local OpenCode clients to a cloud agent OpenCode server (`docs.railway.com/cloud-agents/opencode.md`), and Sandboxes expose an HTTPS execution API (`docs.railway.com/sandboxes/http-api.md`). For scheduled/monitor/PR-triggered runs, see Automations (`docs.railway.com/ai/automations.md`).

## Troubleshoot

- **Feature-availability error:** Enable Sandboxes or Cloud Agents in Priority Boarding (`https://railway.com/account/feature-flags`), not project feature flags.
- **`No project selected` / wrong project:** Check `railway status --json` and `railway ca setup --show`, then pass explicit `--project` and `--environment`.
- **`Unknown template` / `No checkpoint named`:** Templates are machine-local (rebuild with `template build`); checkpoints are environment-scoped (verify environment and `checkpoint list`).
- **Checkpoint capture times out:** Large disk upload still in progress; raise `RAILWAY_HTTP_TIMEOUT` (seconds).
- **Sandbox `exec` exit `124`:** Client `--timeout` expired; increase `--timeout` or use `--detach`.
- **Desktop SSH fails / session dropped:** Check `railway ca list --json`; wake a sleeping agent (`railway ca wake`) or reconnect before creating a replacement VM.
