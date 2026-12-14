// Compile one probe folder with the TypeSpec compiler installed beside it and print what happened as JSON.
// Usage: bun run_probe.mjs <probe-dir>   (the folder holds probe.json, main.tsp and a node_modules link)
// It loads options through resolveCompilerOptions, because compile() alone never reads tspconfig.yaml.
import { readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const dir = resolve(process.argv[2]);
const spec = JSON.parse(readFileSync(join(dir, "probe.json"), "utf8"));
const compilerEntry = join(dir, "node_modules", "@typespec", "compiler", "dist", "src", "index.js");
const { NodeHost, compile, getSourceLocation, resolveCompilerOptions } = await import(pathToFileURL(compilerEntry).href);

const entrypoint = join(dir, "main.tsp");
const [options, configDiagnostics] = await resolveCompilerOptions(NodeHost, {
  cwd: dir,
  entrypoint,
  overrides: { outputDir: join(dir, "out"), emit: spec.emit, options: spec.options },
});
const program = await compile(NodeHost, entrypoint, { ...options, noEmit: spec.emit.length === 0 });

function describe(diagnostic) {
  let where = "";
  try {
    const location = getSourceLocation(diagnostic.target);
    if (location?.file) {
      const position = location.file.getLineAndCharacterOfPosition(location.pos);
      where = `${relative(dir, location.file.path)}:${position.line + 1}`;
    }
  } catch {
    // A diagnostic without a source location still counts; it just has no place to show.
  }
  return { code: diagnostic.code, severity: diagnostic.severity, message: diagnostic.message, where };
}

console.log(JSON.stringify({ diagnostics: [...configDiagnostics, ...program.diagnostics].map(describe) }));
