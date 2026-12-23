#!/usr/bin/env python3
"""Build and run every C# example in SKILL.md and references/ next to this file.

An example is a ```csharp block whose first line is `// file: <name>.cs`.
It ends in one of two tails:
  // Output:  the exact expected stdout. The build must have zero warnings.
  // Errors:  the exact set of diagnostic IDs. The build must fail.
Pass example names to check only those. Exit status is the number of failures.
"""
import pathlib
import re
import subprocess
import sys
import tempfile


def check_example(name, body, root):
    tail = re.search(r"^// (Output|Errors):\n", body, re.M)
    if tail is None:
        print(f"FAIL {name}: no // Output: or // Errors: tail")
        return False
    lines = body[tail.end():].strip().splitlines()
    expected = "\n".join(line[3:] if line.startswith("// ") else line.removeprefix("//") for line in lines)
    work = root / name.removesuffix(".cs")
    work.mkdir()
    (work / name).write_text(body)
    project = work / "project"
    converted = subprocess.run(["dotnet", "project", "convert", name, "--output", str(project)],
                               cwd=work, capture_output=True, text=True)
    if converted.returncode:
        print(f"FAIL {name}: {converted.stdout}{converted.stderr}")
        return False
    build = subprocess.run(["dotnet", "build", "--disable-build-servers"], cwd=project, capture_output=True, text=True)
    diagnostics = sorted({line.strip() for line in build.stdout.splitlines() if ": warning " in line or ": error " in line})
    if tail.group(1) == "Errors":
        ids = sorted({m.group(1) for line in diagnostics if (m := re.search(r": (?:warning|error) (\w+):", line))})
        ok = build.returncode != 0 and ids == sorted(expected.splitlines())
        got = "\n".join(ids)
    elif build.returncode:
        ok = False
        got = f"Build exited with code {build.returncode}.\n{build.stderr.strip()}"
    else:
        run = subprocess.run(["dotnet", "run", "--no-build", "--disable-build-servers"],
                             cwd=project, capture_output=True, text=True)
        ok = not diagnostics and run.returncode == 0 and run.stdout.strip() == expected
        got = run.stdout.strip() + run.stderr.strip()
        if run.returncode:
            got += f"\nProcess exited with code {run.returncode}."
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        print("\n".join(diagnostics) or (build.stdout[-2000:] if build.returncode else ""))
        print(f"--- expected\n{expected}\n--- got\n{got}")
    return ok


here = pathlib.Path(__file__).resolve().parent
text = "\n".join(page.read_text() for page in [here / "SKILL.md", *sorted((here / "references").glob("*.md"))])
fence = "`" * 3
blocks = re.findall(fence + r"csharp\n// file: (\S+)\n(.*?)" + fence, text, re.S)
only = set(sys.argv[1:])
if only:
    unknown = only.difference(name for name, _ in blocks)
    if unknown:
        sys.exit("Unknown example name(s): " + ", ".join(sorted(unknown)))
    blocks = [(name, body) for name, body in blocks if name in only]

with tempfile.TemporaryDirectory(prefix="csharp-15-") as temp:
    root = pathlib.Path(temp)
    sdk = subprocess.run(["dotnet", "--version"], cwd=root, capture_output=True, text=True).stdout.strip()
    print(f"SDK {sdk}, {len(blocks)} examples, work dir {root}")
    failures = sum(not check_example(name, body, root) for name, body in blocks)
sys.exit(failures)
