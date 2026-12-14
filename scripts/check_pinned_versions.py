#!/usr/bin/env python3
"""Fail when a skill is pinned to a package version that is no longer the newest stable one in its registry.

A skill's verifier keeps passing against the version it pins, so a new release would go unnoticed and
the skill would age quietly. CI runs this check once a week and on a manual start, not on pull requests:
a new release should start an update of the skill, not block an unrelated change.
"""
import gzip
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRATION = "https://api.nuget.org/v3/registration5-gz-semver2/{}/index.json"
NPM_LATEST = "https://registry.npmjs.org/{}/latest"
# Registry, package, the JSON file that pins it, and the path of the version inside that file.
PINS = [
    ("nuget.org", "MSTest.Sdk", "plugins/ancplua/skills/mstest/assets/runner-evidence/global.json", ("msbuild-sdks", "MSTest.Sdk")),
    ("nuget.org", "MSTest.Sdk", "plugins/ancplua/skills/mstest-assertions/examples/global.json", ("msbuild-sdks", "MSTest.Sdk")),
    # The other @typespec packages in that file follow the compiler; nami-typespec/scripts/verify.py moves them together.
    ("npm", "@typespec/compiler", "plugins/ancplua/skills/nami-typespec/scripts/package.json", ("dependencies", "@typespec/compiler")),
]


def fetch(url: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "claude-skills-pin-check"}), timeout=60) as response:
        data = response.read()
    return json.loads(gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data)


def newest_on_npm(package: str) -> str:
    """The version behind npm's `latest` tag, which a package's prereleases do not move."""
    return fetch(NPM_LATEST.format(package))["version"]


def newest_stable(package: str) -> str:
    """The highest listed version on nuget.org without a prerelease label."""
    versions = []
    for page in fetch(REGISTRATION.format(package.lower()))["items"]:
        for leaf in page.get("items") or fetch(page["@id"])["items"]:
            entry = leaf["catalogEntry"]
            version = entry["version"].split("+", 1)[0]
            if entry.get("listed") is not False and "-" not in version:
                versions.append(version)
    if not versions:
        raise SystemExit(f"nuget.org lists no stable version of {package}")
    return max(versions, key=lambda value: tuple(int(part) for part in value.split(".")))


def pinned(path: str, keys: tuple[str, ...]) -> str:
    value = json.loads((ROOT / path).read_text(encoding="utf-8"))
    for key in keys:
        value = value[key]
    return value


def main() -> int:
    newest: dict[str, str] = {}
    stale = 0
    for registry, package, path, keys in PINS:
        if package not in newest:
            newest[package] = newest_on_npm(package) if registry == "npm" else newest_stable(package)
        current = newest[package]
        pin = pinned(path, keys)
        ok = pin == current
        stale += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {path}: {package} {pin}" + ("" if ok else f", {registry} has {current}"))
    if stale:
        print("Recheck the skill against the new version: run its verifier with it, update what changed, then raise the pin.")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
