# Diagnostics Lookup and Live Verification Probes

Verified **2026-12-14** against `ANcpLua/nami` (`71ed3d9`) and `@typespec/compiler@1.19.0`.

## Troubleshooting by diagnostic or symptom

| Diagnostic or symptom | Root cause | Fix |
| --- | --- | --- |
| `TS2307` on clean CI `tsc -b` (`emitters/ts-types`) | Missing project reference to `../csharp` (hidden locally by stale `dist/`) | Add `{ "path": "../csharp" }` in `references`, delete `dist/` + `*.tsbuildinfo`, re-run `bun run compile` |
| `auto-decorator-disabled` / `typeref-disabled` / `union-extends-disabled` | Flag not loaded (missing `features:`, file-path import, config diagnostic, or `compile()` without `resolveCompilerOptions`) | Add `kind: project` + `features:`, import as package, fix config diagnostics, or resolve via `resolveCompilerOptions` |
| `config-project-only-option` | `features:` without `kind: project` | Add `kind: project` to `tspconfig.yaml` |
| `config-project-not-as-cli-config` | `kind: project` file passed via `--config` / `configPath` | Omit `--config`/`configPath` and rely on `cwd` discovery |
| `augment-decorator-target` | `@@dec(Model.prop::type, ...)` targets a template parameter (`1.19.0` error) | Augment `Model.prop` or the concrete target type |
| `extend-union` (`modelExpression`) | `union U extends { ... }` or `alias A = { ... }` used a `ModelExpression` | Use a named `Model`/`Scalar`/`Enum`/`Union`, or alias spread + `@discriminated` |
| `invalid-ref` (`internal`) | Contract names an `internal model` from an emitter library | Pass a `#{ ... }` object literal to the decorator |
| `CS0542`, `void`, empty type name, or `object` in C# | Hit one of the 9 silent valid-TypeSpec emitter hazards | See [emitter-contracts-and-hazards.md](emitter-contracts-and-hazards.md) |
| `numeric 64-bit values need explicit safe-integer bounds` | Bare `int64`/`uint64` in wire schema without safe bounds | Add `@encode(string)` or use `Common.JsonInteger` |
| `C# contract validator does not implement '<key>'` | Schema emitted a keyword outside `emit-schemas.mjs`'s allowlist | Use portable TypeSpec decorators or extend both the C# validator and `emit-schemas.mjs` |
| `@encodedName` missing in `json-schema/raw/*.schema.json` | `@typespec/json-schema@1.19.0` ignores `@encodedName` | Read wire schemas from `json-schema/<tool>.{input,result}.json` |
| `#suppress` ignored when custom lint rule fires | Rule reported on `docData.sourceTarget` from external `@@doc` | Gate `sourceTarget` with `writtenOn(decl, sourceTarget)` |
| `check-suppressions.mjs` fails | Suppression is unused, undecidable, or lacks a reason | Run `bun scripts/check-suppressions.mjs --fix` or add a reason |

## Verifying unfamiliar TypeSpec behavior live

1. **Check installed typings:** `grep -rn "export declare function getDocData" contracts/node_modules/@typespec/compiler/dist --include='*.d.ts'` and `contracts/typespec-api-reference.json`.
2. **Scratch probe (<100 ms under Bun):** Create a temp folder outside `nami` with `main.tsp`, `tspconfig.yaml` (`kind: project`), optional zero-build `probe.mts`, and symlink `node_modules -> ~/RiderProjects/nami/contracts/node_modules`. Run `bun --bun node_modules/@typespec/compiler/cmd/tsp.js compile main.tsp`.
3. **Living `1.19` playground (`~/RiderProjects/typespec`, branch `playground/neon`, `BIS.md`):** Run `bun run check --all-features --code '...'`, `bun run check --watch`, `bun run matrix`, or `bun run verify`.
