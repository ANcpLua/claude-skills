#!/usr/bin/env python3
"""Export Gemini Web-compatible skill folders from the skills of every plugin in plugins/.

Measured on Gemini Web on 2026-12-04:
- Skill upload accepts `.md` and `.json`, rejects `.cs`, `.csproj`, `.props` and `.targets`,
  and silently drops extensionless files (such as `LICENSE`) and dotfiles (such as `.editorconfig`).
- Gemini Chat blocks any skill containing a `.py` script, even though the upload dialog lists `PY`.
  Re-tested 2026-12-06: the upload accepts `.py` (as support.google.com/gemini/answer/17094296 says), but
  invoking a skill that contains one failed twice; the same skill without it loaded.

This script builds upload-ready directories outside the repository so `plugins/<plugin>/skills/`
remains the single source of truth. By default it copies `.md` and `.json` files byte-identically
so SHA-256 hashes match the source repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path

from repo_plugins import skills as repo_skills

ROOT = Path(__file__).resolve().parents[1]
PLUGINS_ROOT = ROOT / "plugins"
SKILLS = repo_skills(ROOT)  # every skill folder of every plugin, by name
ALLOWED_SUFFIXES = {".md", ".json"}
HARNESS_PREFIXES = (
    ("probes",),
    ("verification",),
    ("assets", "runner-evidence"),
    ("scripts",),
)
WRAP_PREFIXES = ("examples", "polyfills")
EXCLUDED_SKILLS = {
    "agent-outbox": "requires claude.ai ArtifactData database tools and ships outbox.html",
    "competitive-review": "runs only on the Mac, on agy's sign-in or the Gemini key Vitals holds, and ships run.py",
    "nihil": "searches repositories, asks gh and builds a copy in a shell, which Gemini Web doesn't have",
    "probes": "runs its Python tools in a shell on the files at hand, which Gemini Web doesn't have",
    "px-check": "reads Claude Code session logs on disk, which Gemini Web doesn't have, and ships px.py",
    "tgc": "runs only on the Mac (tmux and agy on Alexander's sign-in) and ships fleet.py",
    "crew": "runs only on the Mac (tmux, agy and agent-mail on Alexander's sign-in) and ships scripts/crew",
}
DEFAULT_SKILLS = (
    "csharp-15",
    "csharp-union-types",
    "document-requests",
    "editing-instructions",
    "mac-agents",
    "mstest",
    "mstest-assertions",
    "nami-typespec",
    "writing-documents",
)
KEBAB_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MD_LINK_RE = re.compile(r"(\[[^\]]*\]\()([^)]+)(\))")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git_head_sha(repo_root: Path) -> str | None:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip() if proc.returncode == 0 else None


def is_ignored_artifact(rel: Path) -> bool:
    return "__pycache__" in rel.parts or rel.name == ".DS_Store"


def is_dot_path(rel: Path) -> bool:
    return any(part.startswith(".") for part in rel.parts)


def is_harness_path(rel: Path) -> bool:
    parts = rel.parts
    return any(parts[: len(prefix)] == prefix for prefix in HARNESS_PREFIXES)


def should_keep(rel: Path, *, drop_harnesses: bool) -> tuple[bool, str | None]:
    if is_dot_path(rel):
        return False, "dotfile"
    if drop_harnesses and is_harness_path(rel):
        return False, "harness"
    suffix = rel.suffix.lower()
    if not suffix:
        return False, "no_extension"
    if suffix == ".py":
        return False, "python_script_blocked_by_gemini_chat"
    if suffix not in ALLOWED_SUFFIXES:
        return False, f"unsupported_extension:{suffix}"
    return True, None


def wrap_cs_as_markdown(rel: Path, source_text: str) -> str:
    body = source_text.rstrip("\n")
    longest_run = max((len(m.group(0)) for m in re.finditer(r"`+", body)), default=0)
    fence = "`" * max(3, longest_run + 1)
    return (
        f"# `{rel.as_posix()}`\n\n"
        "<!-- Wrapped from canonical .cs source for Gemini Web skill upload. -->\n\n"
        f"{fence}csharp\n{body}\n{fence}\n"
    )


FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
LINK_OR_CODE_RE = re.compile(MD_LINK_RE.pattern + r"|(?<!`)(?P<ticks>`+)(?!`).+?(?<!`)(?P=ticks)(?!`)", re.DOTALL)


def rewrite_markdown_links(
    text: str, replace_link: Callable[[re.Match[str]], str]
) -> str:
    """Apply MD_LINK_RE outside fenced code blocks and code spans that aren't a link's own text."""
    out: list[str] = []
    prose_buf: list[str] = []
    fence_char: str | None = None
    fence_len = 0

    def flush_prose() -> None:
        if not prose_buf:
            return
        chunk = "".join(prose_buf)
        prose_buf.clear()
        # Whichever starts first counts: a link may have a code span as its text, [`IUnion.cs`](IUnion.cs), and a
        # code span may hold what looks like a link. Until 2026-12-23 the first kind was passed over without a word.
        pos = 0
        for match in LINK_OR_CODE_RE.finditer(chunk):
            out.append(chunk[pos : match.start()])
            link = MD_LINK_RE.fullmatch(match.group(0))
            out.append(replace_link(link) if link else match.group(0))
            pos = match.end()
        out.append(chunk[pos:])

    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        if fence_char is None:
            m = FENCE_OPEN_RE.match(stripped)
            if m:
                marker, info = m.groups()
                if not (marker[0] == "`" and "`" in info):
                    flush_prose()
                    fence_char = marker[0]
                    fence_len = len(marker)
                    out.append(line)
                    continue
            prose_buf.append(line)
        else:
            out.append(line)
            close_m = re.match(
                rf"^ {{0,3}}{re.escape(fence_char)}{{{fence_len},}} *$", stripped
            )
            if close_m:
                fence_char = None
                fence_len = 0

    flush_prose()
    return "".join(out)


def split_link_target(raw: str) -> tuple[str, str]:
    target = raw.strip()
    if "#" in target:
        path_part, frag = target.split("#", 1)
        return path_part, "#" + frag
    return target, ""


def export_skill(
    skill_dir: Path,
    out_dir: Path,
    *,
    drop_harnesses: bool = False,
    wrap_examples: bool = False,
    write_zip: bool = False,
) -> dict[str, object]:
    name = skill_dir.name
    if not KEBAB_RE.fullmatch(name):
        raise ValueError(f"skill folder {name!r} is not kebab-case")
    if not (skill_dir / "SKILL.md").is_file():
        raise ValueError(f"skill folder {name!r} is missing SKILL.md")

    dest_dir = out_dir / name
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    kept: dict[str, str] = {}
    dropped: list[dict[str, str]] = []
    source_files: dict[str, Path] = {}

    for path in sorted(skill_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(skill_dir)
        if is_ignored_artifact(rel):
            continue
        rel_posix = rel.as_posix()
        source_files[rel_posix] = path
        keep, reason = should_keep(rel, drop_harnesses=drop_harnesses)
        if keep:
            data = path.read_bytes()
            target = dest_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            kept[rel_posix] = sha256_bytes(data)
        else:
            dropped.append({"path": rel_posix, "reason": reason or "filtered"})

    wrapped: dict[str, str] = {}
    dangling_links: list[dict[str, str]] = []
    skill_root_resolved = skill_dir.resolve()

    for rel_posix in sorted(list(kept)):
        if not rel_posix.lower().endswith(".md"):
            continue
        md_dest = dest_dir / rel_posix
        md_src_parent = (skill_dir / rel_posix).parent
        original = md_dest.read_text(encoding="utf-8")

        def replace_link(match: re.Match[str]) -> str:
            prefix, raw_target, suffix = match.groups()
            path_part, frag = split_link_target(raw_target)
            if not path_part or path_part.startswith(("http://", "https://", "mailto:", "file:")):
                return match.group(0)
            resolved = (md_src_parent / path_part).resolve()
            try:
                target_rel = resolved.relative_to(skill_root_resolved)
            except ValueError:
                return match.group(0)
            target_posix = target_rel.as_posix()
            if not resolved.is_file() or target_posix in kept:
                return match.group(0)
            if (
                wrap_examples
                and target_rel.suffix.lower() == ".cs"
                and target_rel.parts
                and target_rel.parts[0] in WRAP_PREFIXES
                and not (drop_harnesses and is_harness_path(target_rel))
            ):
                wrapped_posix = f"{target_posix}.md"
                if wrapped_posix not in wrapped:
                    wrapped_text = wrap_cs_as_markdown(
                        target_rel, resolved.read_text(encoding="utf-8")
                    )
                    wrapped_bytes = wrapped_text.encode("utf-8")
                    wrapped_dest = dest_dir / wrapped_posix
                    wrapped_dest.parent.mkdir(parents=True, exist_ok=True)
                    wrapped_dest.write_bytes(wrapped_bytes)
                    wrapped[wrapped_posix] = sha256_bytes(wrapped_bytes)
                return f"{prefix}{path_part}.md{frag}{suffix}"
            dangling_links.append({"source": rel_posix, "target": path_part, "resolved": target_posix})
            return match.group(0)

        updated = rewrite_markdown_links(original, replace_link)
        if updated != original:
            encoded = updated.encode("utf-8")
            md_dest.write_bytes(encoded)
            kept[rel_posix] = sha256_bytes(encoded)

    # Hard guard: never leave a Python script or unsupported file in an exported skill folder.
    for exported in sorted(dest_dir.rglob("*")):
        if not exported.is_file():
            continue
        rel = exported.relative_to(dest_dir)
        if is_dot_path(rel) or exported.suffix.lower() not in ALLOWED_SUFFIXES:
            raise AssertionError(f"disallowed file exported in {name}: {rel.as_posix()}")

    zip_path: str | None = None
    if write_zip:
        archive = out_dir / f"{name}.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for exported in sorted(dest_dir.rglob("*")):
                if exported.is_file():
                    arcname = Path(name) / exported.relative_to(dest_dir)
                    zf.write(exported, arcname.as_posix())
        zip_path = archive.name

    return {
        "skill": name,
        "sourceFiles": len(source_files),
        "exportedFiles": len(kept) + len(wrapped),
        "kept": kept,
        "wrapped": wrapped,
        "dropped": dropped,
        "danglingLinks": dangling_links,
        **({"zip": zip_path} if zip_path else {}),
    }


def skill_dirs(skills_root: Path | None) -> dict[str, Path]:
    """The skill folders to export from, by name: every plugin's in this repository, or those in --skills-root
    (gemini-web-skill-sync passes RefTrace's that way)."""
    if skills_root is None:
        return dict(SKILLS)
    return {path.name: path for path in sorted(skills_root.iterdir()) if path.is_dir()} if skills_root.is_dir() else {}


def validate_output_dir(out_dir: Path, plugins_dir: Path) -> None:
    resolved_out = out_dir.resolve()
    plugins_dir = plugins_dir.resolve()
    if resolved_out == plugins_dir or plugins_dir in resolved_out.parents:
        raise ValueError(
            f"refusing to write exported output inside plugins directory: {resolved_out}"
        )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export Gemini Web-uploadable skill folders from every plugin's skills in plugins/."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(tempfile.gettempdir()) / "gemini-web-skills",
        help="Destination directory outside plugins/ (default: <tempdir>/gemini-web-skills).",
    )
    parser.add_argument(
        "--skills",
        nargs="+",
        help="Specific skill folder names to export (default: the web-usable skills in DEFAULT_SKILLS).",
    )
    parser.add_argument(
        "--skills-root",
        type=Path,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--drop-harnesses",
        action="store_true",
        help="Also drop probes/, verification/, assets/runner-evidence/ and scripts/ (including .json inside them).",
    )
    parser.add_argument(
        "--wrap-examples",
        action="store_true",
        help="Wrap linked .cs files under examples/ and polyfills/ as fenced .cs.md files and rewrite relative links.",
    )
    parser.add_argument(
        "--zip",
        action="store_true",
        help="Also write <output>/<skill>.zip archive for each exported skill.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        help="Optional path to write the JSON export manifest with SHA-256 hashes and dropped files.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    skills_root: Path | None = args.skills_root
    try:
        validate_output_dir(args.output, PLUGINS_ROOT if skills_root is None else skills_root.resolve().parents[1])
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    folders = skill_dirs(skills_root)
    selected = list(args.skills) if args.skills else list(DEFAULT_SKILLS)
    missing = [name for name in selected if name not in folders]
    if missing:
        print(f"error: unknown skill(s): {', '.join(missing)}", file=sys.stderr)
        return 2

    args.output.mkdir(parents=True, exist_ok=True)
    results = []
    for name in selected:
        info = export_skill(
            folders[name],
            args.output,
            drop_harnesses=args.drop_harnesses,
            wrap_examples=args.wrap_examples,
            write_zip=args.zip,
        )
        results.append(info)
        wrapped_note = f", +{len(info['wrapped'])} wrapped" if info["wrapped"] else ""
        print(
            f"{name:22} {info['exportedFiles']:2}/{info['sourceFiles']:<2} files"
            f"{wrapped_note}  dangling_links={len(info['danglingLinks'])}"
        )

    if args.manifest:
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "sourceCommit": git_head_sha(ROOT),
            "allowedSuffixes": sorted(ALLOWED_SUFFIXES),
            "dropHarnesses": args.drop_harnesses,
            "wrapExamples": args.wrap_examples,
            "excludedByDefault": EXCLUDED_SKILLS,
            "skills": results,
        }
        args.manifest.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    return 0


if __name__ == "__main__":
    sys.exit(main())
