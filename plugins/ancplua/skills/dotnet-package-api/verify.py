#!/usr/bin/env python3
"""Prove the commands and facts in SKILL.md against nuget.org and the notes repository.

Uses `ref` from REF when set, otherwise installs the RefTrace version named in SKILL.md into a
temporary folder. Needs the .NET 11 SDK and network access.
"""
import os
import re
import shlex
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

SKILL = Path(__file__).resolve().parent / "SKILL.md"
NOTES = "https://raw.githubusercontent.com/ANcpLua/dotnet-api-notes/main/packages/System.CommandLine/"


def main() -> int:
    text = SKILL.read_text(encoding="utf-8")
    version = re.search(r"version (\d+\.\d+\.\d+) or later", text).group(1)
    with tempfile.TemporaryDirectory(prefix="dotnet-package-api-") as folder:
        if os.environ.get("REF"):
            ref = shlex.split(os.environ["REF"])
        else:
            subprocess.run(["dotnet", "tool", "install", "RefTrace", "--version", version, "--tool-path", folder],
                           check=True, capture_output=True, text=True)
            ref = [str(Path(folder) / ("ref.exe" if os.name == "nt" else "ref"))]

        def run(*arguments: str) -> str:
            result = subprocess.run([*ref, *arguments], capture_output=True, text=True, encoding="utf-8")
            if result.returncode != 0:
                raise SystemExit(f"FAIL ref {' '.join(arguments)}: exit {result.returncode}\n{result.stderr or result.stdout}")
            return result.stdout

        checks = []
        newest = run("api", "System.CommandLine")
        checks.append(("the newest listed stable version prints a version header",
                       re.match(r"# System\.CommandLine \d+\.\d+\.\d+\n", newest) is not None))
        filtered = run("api", "System.CommandLine", "3.0.0", "--type", "System.CommandLine.Option*")
        checks.append(("--type narrows the listing and generic names carry a backtick",
                       "class System.CommandLine.Option`1<T> : System.CommandLine.Option" in filtered
                       and "System.CommandLine.Argument\n" not in filtered))
        checks.append(("the header names publish date, framework folder and SHA-256",
                       "published 2026-11-10T13:09:04Z, framework folder net10.0" in filtered and "SHA-256 " in filtered))
        changes = run("api", "System.CommandLine", "3.0.0", "--since", "2.0.15")
        checks.append(("--since lists what 3.0.0 added to 2.0.15",
                       "+ public System.Boolean CaptureRemainingTokens { get:public; set:public; }" in changes))
        mstest = run("api", "MSTest.TestFramework", "4.5.3")
        checks.append(("experimental and obsolete APIs carry their marker",
                       "[experimental MSTESTEXP] interface Microsoft.VisualStudio.TestTools.UnitTesting.ITestFilter" in mstest
                       and "[obsolete error: Assert.Equals should not be used for Assertions." in mstest))
        checks.append(("an assembly referenced through the package's build files is listed",
                       "## buildTransitive/net9.0/MSTest.TestFramework.Extensions.dll" in mstest))
        roslyn = run("api", "Microsoft.CodeAnalysis.CSharp", "5.12.0", "--type", "Microsoft.CodeAnalysis.CSharp.LanguageVersion")
        checks.append(("the analyzer pin 5.12.0 is readable and knows C# 15", "CSharp15" in roslyn))

        for name in ("sourceapi.md", "CHANGES.md", "microsoftlearnmcpdocumentation.md"):
            with urllib.request.urlopen(NOTES + name, timeout=60) as response:
                first = response.read().decode("utf-8").split("\n", 1)[0]
            checks.append((f"the notes repository serves {name}", first.startswith("# System.CommandLine")))

    for label, passed in checks:
        print(f"{'PASS' if passed else 'FAIL'}  {label}")
    return 0 if all(passed for _, passed in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
