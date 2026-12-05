---
name: react-bits
description: "Use when a task considers, installs, configures, or reviews React Bits Pro (pro.reactbits.dev, react-bits-pro CLI, @reactbits-starter, @reactbits-pro, App UI blocks, Agent Kit skills/prompts/recipes, Ultimate templates, or mcp.reactbits.dev) for Alexander's sites: choosing whether React Bits fits a repository (Astro with React islands vs. the Angular portfolio), picking matching Agent Kit items and templates, enforcing static-surface, viewport-hydration, reduced-motion, Save-Data and byte-budget gates, keeping licensed source out of public repositories, or wiring REACTBITS_LICENSE_KEY locally. Not for plain unstyled shadcn/ui primitives, Angular component work, Railway deploys (use use-railway), credential registry updates (use vitals-keys), or editing unrelated SKILL.md files (use editing-instructions)."
---

# React Bits Pro in Alexander's repositories

This skill records where Alexander's **React Bits Pro (Ultimate)** license applies, the license boundary for public repositories, which upstream Agent Kit items fit each site, the engineering gates carried forward from `ANcpLua/qyl.at`, and how local setup works on Alexander's Mac. It intentionally does not repeat React Bits Pro's proprietary integration guide, component catalog, harmonization rules, or Agent Kit prose; once working in a licensed project, pull `@reactbits-starter/skill` locally or query `https://mcp.reactbits.dev/mcp` for live catalog details, props, previews, and import statements (checked 2026-12-04).

## License boundary (read before committing files)

Sources: React Bits Pro License Agreement v2.2 (`pro.reactbits.dev/license`, effective 2026-09-11) and Agent Kit License v1.1 (bundled `LICENSE.md` inside `@reactbits-pro/skill-terminal-dark`, inspected 2026-12-04).

- **Single-developer seat, perpetual download rights:** Ultimate covers Alexander for unlimited personal, client, and commercial projects. Versions downloaded while active remain usable unless refunded (Agreement §§2.1–2.2, 6.4).
- **Published Output is yours:** Deployed websites, apps, and compiled bundles built with React Bits Pro belong to Alexander with no attribution or royalty required (Agreement §2.3; Agent Kit License §2).
- **Keep Product source out of public repositories:** Components, marketing blocks, App UI blocks, templates, Agent Kit files (`skill-*`, `prompt-*`, `recipe-*`), and `@reactbits-starter/skill` count as licensed Product (Agreement §1). Redistributing or publishing them—original, modified, or partial—in public Git repositories, starter kits, gists, forums, or public agent-skill libraries is prohibited, including hosting them where unlicensed AI agents can fetch them (Agreement §§2.4–2.5; Agent Kit License §§3–4).
- **Practical default:** Put any codebase that commits React Bits Pro components, blocks, templates, or Agent Kit files in a **private** repository, and keep `.env.local` gitignored. If an Agent Kit item is tested inside a public repo for standalone design guidance, keep the installed file untracked and outside Git history.
- **License key privacy:** Registry requests are logged per key (Agreement §2.7). Reference the key by its Vitals registry name rather than writing or printing the value.

## Where React Bits Pro applies

| Repository / target | Stack (checked 2026-12-04) | Visibility | Fits React Bits Pro? | Notes |
| --- | --- | --- | --- | --- |
| `ANcpLua/qyl.at` | Astro 7.3.8, `@astrojs/react` 7.0.1, React 19.3, Tailwind v4.3.3, Motion 14.1, Three.js 0.186 (`package.json`) | Private (checked 2026-12-05) | **Reference pattern only (archived)** | Archived on 2026-12-03 (`qyl.at/CLAUDE.md`); `qyl.at` returns a 302 redirect to `lab.qyl.at` (`ANcpLua/advanced-web-with-opus`, private). Skip new work or deploys unless a task explicitly reopens it. |
| Future Astro + React islands or Next.js / React 18–19 sites | React client components + Tailwind v4 | **Private** | **Yes** | Primary target for `@reactbits-starter/*` components, `@reactbits-pro/*` marketing blocks, and App UI blocks (dashboards, agent consoles). |
| `ANcpLua/portfolio` (`ancplua.up.railway.app`) | Angular 22.0.4, `@angular/ssr`, Tailwind v4.3.3, OGL, Lenis, Matter.js (`package.json`, commits `4139b4b` and `2e2270a` of 2026-12-02) | Public (MIT template) | **No (code)** | React components and blocks do not install into Angular, and the repository is published under MIT. Only use React Bits Pro code if Alexander starts a separate **private** React/Next.js/Astro rebuild (note: `pro.reactbits.dev/docs/templates` offers `portfolio-template` free, while Ultimate templates stay private in source). |
| Generic unstyled UI primitives | Buttons, inputs, standard dialogs | Any | **No** | Use the standard `shadcn` registry instead. |

## Site-to-Agent-Kit and template mapping

Catalog slugs verified against `pro.reactbits.dev/changelog` (latest entry 2026-11-17), `pro.reactbits.dev/docs/templates`, and `@reactbits-starter/skill` v3.3 on 2026-12-04. Install only the selected items into a local private workspace and read their installed files for full guidance.

- **Technical documentation or developer-tool product site** (pattern established by `qyl.at`; also future analyzer, SDK, or observability product sites):
  - Design skills (`@reactbits-pro/skill-<slug>`): `terminal-dark` (free tier), `dark-precision`, `swiss-grid`, `blueprint`, `bento-grid`.
  - Page prompts (`@reactbits-pro/prompt-<slug>`): `developer-tool`, `ai-product`, `saas`.
  - Full-page recipes (`@reactbits-pro/recipe-<slug>`): `product-launch`, `saas-homepage`, `pricing-page`.
  - Ultimate template `.zip` references: `agentframe-template`, `genai-template`, `security-template`, `arclight-template`.
- **Possible future private React/Astro portfolio rebuild** (not the live public Angular 22 repo):
  - Design skills: `swiss-grid`, `editorial`, `apple-minimal`, `dark-precision`, `blueprint`.
  - Page prompt: `portfolio` (added 2026-11-10).
  - Recipe: `portfolio-site` (added 2026-11-10).
  - Template `.zip` references: `minimal-landing`, `portfolio-template` (free), `shader-template`.
- **Signed-in consoles, telemetry dashboards, or agent UIs** (private React apps):
  - App UI blocks (`@reactbits-pro/<slug>`): prefer the **Default** monochrome style for technical consoles and AI/agent interfaces (added 2026-08-09); reserve the **Sorbet** style (`-sorbet`, added 2026-10-18) for warmer consumer-facing apps.

Combine one design skill with one page prompt (plus a recipe when assembling a full page) rather than stacking conflicting design skills.

## Engineering constraints (from `ANcpLua/qyl.at`, checked 2026-12-04)

Carry these gates into any Astro + React islands or static marketing site that embeds animated or WebGL React Bits components (`qyl.at` sources: `src/components/EffectStage.astro`, `src/scripts/effects.ts`, `scripts/check-artifacts.mjs`, `tests/effects.spec.ts`, `tests/performance.spec.ts`):

1. **Static reading surface first:** Render full HTML (`h1`, real `<nav><a href=...>`, readable copy) and a still SVG/image poster without JS. Set `loading="eager"` and `fetchpriority="high"` only on the above-the-fold hero poster; use `loading="lazy"` below. Keep zero executable inline `<script>` tags so `Content-Security-Policy: default-src 'self'` passes without `'unsafe-inline'`.
2. **Viewport-triggered loading and teardown:** Observe each `[data-effect]` stage via `IntersectionObserver` (`threshold: 0.03`). Delay dynamic `import(...)` of React and Three.js by `650 ms` after intersection so first paint settles first. Run at most one active effect at a time across scroll chapters, and unmount/release WebGL canvases when a stage leaves the viewport, on `visibilitychange` (`document.hidden`), and on `pagehide` (re-observe on bfcache `pageshow`).
3. **Reduced motion, data saving, and compact screens:** Autoplay only when `!matchMedia('(prefers-reduced-motion: reduce)').matches`, `!navigator.connection?.saveData`, and—for tall scroll-runway effects (`240svh`)—not on compact viewports (`max-width: 767px`). Under reduced motion, fetch zero 3D/effect chunks. Include an explicit `Play motion` / `Pause motion` toggle (`min-h-11`, `aria-pressed`, polite `aria-live` status span) so visitors can pause or opt in.
4. **Layout and accessibility checks:** Verify zero horizontal overflow (`scrollWidth <= viewportWidth`) at `375`, `768`, and `1440` px, and zero serious or critical `axe-core` violations. Give every WebGL scene a sized wrapper and every App UI block a height-bounded container.
5. **Byte, DOM, and font budgets** (`gzip` level 9, measured across static import graphs and separately across dynamic `import()` graphs):
   - Docs routes (`/docs/*`): initial JS `<= 30,000 B`, CSS `<= 15,000 B`, initial total (HTML + initial scripts + styles + fonts + eager images) `<= 350,000 B`.
   - Landing / non-docs routes: initial JS `<= 120,000 B`, CSS `<= 20,000 B`, initial total `<= 600,000 B`.
   - Deferred dynamic-import JS per route: `<= 650,000 B`.
   - DOM elements: `< 1,500` per route.
   - Fonts: self-hosted variable WOFF2 with metric-compatible fallback (`fontaine`), avoiding unexpected third-party subresource requests.
6. **Runtime performance harness:** In Playwright under fixed 4G (`170 ms` RTT, `9 Mbps` down, `1.5 Mbps` up) and `4x` CPU throttling (median of 3 runs): `LCP <= 1,800 ms`, `CLS == 0`, `INP p75 <= 150 ms`; on static/reduced-motion routes also `longtaskTotal <= 150 ms` and `longestTask <= 50 ms`.

Replace bundled demo media, placeholder SVGs, and sample copy before publishing (`License Agreement §5.2`).

## Local setup on Alexander's Mac (verified 2026-12-04)

- **Key lookup:** The Ultimate license key lives in the Vitals key registry under **`React Bits Pro license (Ultimate)`** (manage or locate it with `vitals keys`; see `vitals-keys` skill for rotation rules). Write it into a gitignored `.env.local` (mode `0600`) inside the target project or scratch folder as `REACTBITS_LICENSE_KEY`. Keep the literal value out of chat, shell history, command flags (`--key`), commits, and logs.
- **Runtime:** `node`/`npx` are not installed globally on this Mac; `bun` (`1.4.4` via `mise`) provides `bunx --bun`. Use `bunx --bun` in place of upstream `npx` commands (verified with `react-bits-pro 0.1.0` and `shadcn@latest` on 2026-12-04).
- **Verify license:**
  ```sh
  bunx --bun react-bits-pro whoami
  ```
  Reads `REACTBITS_LICENSE_KEY` from the environment or `.env.local` and confirms `Ultimate`.
- **Inspect setup before writing:**
  ```sh
  bunx --bun react-bits-pro init --registries --dry-run
  ```
  Observed on `react-bits-pro 0.1.0` (2026-12-04): when Claude Code is detected, `init` invokes `claude mcp add --transport http --scope user react-bits-pro https://mcp.reactbits.dev/mcp --header "Authorization: Bearer <literal-key>"`, embedding the raw key in `~/.claude.json` and command argv. For `components.json` registries (`@reactbits-starter` and `@reactbits-pro`), it safely writes `"Authorization": "Bearer ${REACTBITS_LICENSE_KEY}"` referencing `.env.local` and ensures `.gitignore` includes `.env.local`. Run `--dry-run` first and check where any credential will land.
- **Install the upstream integration skill locally** (keep uncommitted in public repos):
  ```sh
  bunx --bun shadcn@latest add @reactbits-starter/skill
  ```
- **Agent runtime path for Agent Kit skills:** By default `@reactbits-pro` installs design skills into `.claude/skills/`. For other harnesses, append `?agent=codex` (`.agents/skills/`), `?agent=cursor`, or `?agent=none` (`skills/`, used in `qyl.at/components.json`) to the `@reactbits-pro` registry URL in `components.json`.
- **Selective fetches and templates:** Install only the chosen items in small batches; on HTTP `429`, stop and wait for `Retry-After`. Full project templates download as `.zip` archives from `https://pro.reactbits.dev/docs/templates` while signed in (not via the `shadcn` CLI).

## Sources and verification dates

- `https://pro.reactbits.dev/license` — License Agreement v2.2, effective 2026-09-11 (read 2026-12-04).
- `@reactbits-pro/skill-terminal-dark` bundled `LICENSE.md` — Agent Kit License v1.1 (read 2026-12-04).
- `https://pro.reactbits.dev/changelog` (latest entry 2026-11-17), `/docs/mcp`, `/docs/templates`, `@reactbits-starter/skill` v3.3, and `https://mcp.reactbits.dev/mcp` server `0.2.0` (verified 2026-12-04).
- `ANcpLua/qyl.at` (`CLAUDE.md`, `components.json`, `package.json`, `astro.config.ts`, `src/components/EffectStage.astro`, `src/scripts/effects.ts`, `scripts/check-artifacts.mjs`, `tests/effects.spec.ts`, `tests/performance.spec.ts`, inspected 2026-12-04).
- `ANcpLua/portfolio` (`package.json`, `README.md`, commits `4139b4b` and `2e2270a` of 2026-12-02, inspected 2026-12-04).
