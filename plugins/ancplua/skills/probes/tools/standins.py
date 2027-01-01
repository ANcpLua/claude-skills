#!/usr/bin/env python3
"""standins.py: what does this line of shell really run, in every way that it can go? The real shell answers, and no real tool is started.

    $ python3 tools/standins.py 'pytest -q | tail -1 && git push || echo skipped'
    a = pytest -q
    b = git push
    a  b  the line ends with, and prints
    0  0  0  <a> / <b>
    0  1  0  <a> / <b> / skipped
    1  0  0  <a> / <b>
    1  1  0  <a> / <b> / skipped
    4 ways in bash; - means: never ran

Third row: the tests are red and the push runs all the same, because the pipe ends with the status of `tail`. Nobody has to know the rules
of the shell for that. For scripts, hooks, CI steps: python3 tools/standins.py "$(cat deploy.sh)"

How: a folder alone on PATH holds one small script under the name of every word in the line. It notes that it ran, prints a mark, here
`<a>`, and ends as it was told. The first run lets every call end with 0; then each call that was seen ends with 1 once, and so on, until every
way was gone. Real are only the shell and text tools such as tail, grep, sed, tee, xargs and env. `cd`, `kill` and `source` are stand-ins
too, paths from the root are read as relative ones, and a PATH that the line sets is not used, so the line stays in its own empty folder;
only one that puts such a path together from pieces and writes there itself (`X=/; echo > "${X}tmp/a"`) would get out.
Options: --status 0,1,2 when the line asks for more than well or not; --prints 'git status --porcelain=' (this call prints this text, here
nothing); --stdin TEXT for a hook that reads; --most 40 ways; --shell, which decides much: a step of GitHub Actions runs in 'bash -e', one with
`shell: bash` in 'bash -eo pipefail', and Claude Code on a Mac types into 'zsh -f'.

Misleads: a condition that no command decides (`[ -f x ]`, a variable from outside) looks into an empty folder, so only one of its sides is
shown. A real tool can end with other numbers, or print something that the line asks for: give it with --prints.

Seen: with `set -o pipefail; ` in front the push no longer runs in the ways with red tests; `f || echo` around a function switches its `set -e` off.
"""
import argparse, os, re, shlex, shutil, signal, subprocess, sys, tempfile
from pathlib import Path

REAL = "awk basename bash cat cut date dirname egrep env expr fgrep gtimeout grep head nice nohup printf sed seq sh sort tail tee timeout tr uniq wc xargs zsh".split()
STAND_IN = r"""#!/bin/sh
PATH=/usr/bin:/bin; tab=$(printf '\t')
call=$(printf '%s ' "${0##*/}" "$@" | tr '\n\t' '  '); call=${call% }
case $call in kill\ *) call=$(printf '%s' "$call" | sed 's/ [0-9][0-9]*/ PID/g');; esac
until mkdir "$RAN.lock" 2>/dev/null; do :; done      # two at once must not take the same number
n=$(($(grep -c -F -x -e "$call" "$RAN") + 1)); printf '%s\n' "$call" >> "$RAN"; seq=$(wc -l < "$RAN" | tr -d ' '); rmdir "$RAN.lock"
end=0; while IFS=$tab read -r s k c; do [ "$k" = "$n" ] && [ "$c" = "$call" ] && end=$s; done < "$ENDS"
while IFS=$tab read -r c text; do [ "$c" = "$call" ] && { [ -z "$text" ] || printf '%s\n' "$text"; exit "$end"; }; done < "$SAYS"
bits=; x=$seq; b0=$(printf '\002'); b1=$(printf '\003')
while [ "$x" -gt 0 ]; do [ $((x % 2)) = 0 ] && bits="$b0$bits" || bits="$b1$bits"; x=$((x / 2)); done
case ${0##*/} in QUIET) ;; *) printf '\001%s\004\n' "$bits";; esac; exit "$end"
"""
ENV_WRAP = r"""#!/bin/sh
n=$#; i=0; opts=1
while [ "$i" -lt "$n" ]; do
    a=$1; shift; i=$((i + 1))
    if [ "$opts" = 1 ]; then
        case $a in
            -i|--ignore-environment|-) continue ;;
            -u|--unset)
                if [ "$i" -lt "$n" ]; then
                    b=$1; shift; i=$((i + 1))
                    [ "$b" = PATH ] && continue
                    set -- "$@" "$a" "$b"
                else
                    set -- "$@" "$a"
                fi
                continue ;;
            -uPATH|--unset=PATH|PATH=*) continue ;;
            --split-string=*|-S) set -- "$@" "$a"; continue ;;
            --) opts=0; set -- "$@" "$a"; continue ;;
            -*|*=*) set -- "$@" "$a"; continue ;;
            *) opts=0; set -- "$@" "$a"; continue ;;
        esac
    fi
    set -- "$@" "$a"
done
exec REAL_ENV "$@"
"""
QUIET = "cd kill source sleep mkdir rmdir rm cp mv ln touch chmod chown".replace(" ", "|")
BUILTINS = "".join(f'{b}() {{ "$BOX/{b}" "$@"; }}; ' for b in ("cd", "pushd", "popd", "kill", "source"))
ROOT = r"(?:(?<![\w.~$})/:-])|(?<=:)|(?<=:-))/"            # where a path from the root begins, also in a:/b and ${x:-/b}


def prepare(line, box):
    for name in {*re.findall(r"[\w.+-]+", line), "cd", "pushd", "popd", "kill", "source"} - {".", ".."}:
        if name.lower() in REAL or len(name) > 200:    # HEAD and head are one file on a Mac
            continue
        (box / name).write_text(STAND_IN.replace("QUIET", QUIET))
        (box / name).chmod(0o755)
    for name in REAL:
        real = shutil.which(name)
        if real and name == "env":
            (box / name).write_text(ENV_WRAP.replace("REAL_ENV", shlex.quote(real)))
            (box / name).chmod(0o755)
        elif real:
            (box / name).symlink_to(real)
        elif re.search(rf"\b{name}\b", line):
            sys.exit(f"this machine has no `{name}`, so the line can't be run here")
    line = re.sub(r"(?<![\w$-])PATH(?=\+?=)", "PATH_", line)                             # a line that sets PATH would find the real tools
    line = re.sub(r"\b(env\s+)(?:-i|--ignore-environment|-)(?=\s)", r"\1", line)       # so would one without any PATH
    line = re.sub(r"\bcommand\s+-p(?=\s)", "command", line)
    line = re.sub(ROOT + r"(?:[\w.+-]+/)*s?bin/([\w.+-]+)", r"\1", line)                # /usr/bin/git is git here
    line = re.sub(r"(?m)(^|[;&|({]|\b(?:then|do|else))(\s*)\.(?=\s+\S)", r"\1\2source", line)                      # `. env.sh` is `source env.sh`
    line = re.sub(r"/(?=dev/(?!null\b|std|fd/|tty\b|zero\b|u?random\b))", "", line)
    roots = "|".join(re.escape(x) for x in {*os.listdir("/"), "home", "root", "tmp"} - {"dev"})
    return re.sub(ROOT + rf"(?=(?:{roots})(?:/|\b))", "", line)


FIRST = re.compile(r"(?=(?:^|[;&|({!]|\$\(|\b(?:then|do|else|if|elif|while|until|exec|bash|sh|zsh|env|nohup|time)\s)\s*(?:\w+=\S*\s+)*(\.{0,2}/?[\w.-]+(?:/[\w.-]+)*/?[\w.-]+))", re.M)


def run(line, ends, tmp, a):
    """([(call, how many times it had run)], status of the line, what it printed)"""
    here = tmp / "run"                                 # the same place each time: a call may hold its path
    shutil.rmtree(here, ignore_errors=True)
    work = here / "a/b/c/d/e/f/g/work"                 # deep, so that `../../x` stays inside too
    work.mkdir(parents=True)
    files = {k: here / k for k in ("RAN", "ENDS", "SAYS")}
    files["RAN"].write_text("")
    files["ENDS"].write_text("".join(f"{s}\t{n}\t{call}\n" for (call, n), s in ends.items()))
    # a call can hold a `=` itself, so each one may be the end of it; only what is really called is ever looked up
    files["SAYS"].write_text("".join(f"{x[:m.start()]}\t{x[m.end():]}\n" for x in a.prints for m in re.finditer("=", x)))
    (work / ".line").write_text(BUILTINS + line + "\n")
    for path in re.findall(r"[\w.-]+(?:/[\w.-]+)+", line):
        if ".." not in path:
            (work / path).parent.mkdir(parents=True, exist_ok=True)
    for path in FIRST.findall(line):                   # ./gradlew, scripts/build.sh: a stand-in at that place
        if "/" in path and ".." not in path and not (work / path).exists():
            (work / path).write_text(STAND_IN.replace("QUIET", QUIET))
            (work / path).chmod(0o755)
    env = {"PATH": str(tmp / "box"), "BOX": str(tmp / "box"), "HOME": str(work), "TMPDIR": str(work), "LC_ALL": "en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8", **{k: str(v) for k, v in files.items()}}
    p = subprocess.Popen([*a.shell, ".line"], cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        out, end = p.communicate(a.stdin.encode(), timeout=a.timeout)[0], p.returncode
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        out, end = p.communicate()[0], "no end"
    raw_calls = files["RAN"].read_text().splitlines()
    calls, count = [], {}
    for raw in raw_calls:
        count[raw] = count.get(raw, 0) + 1
        calls.append((raw, count[raw]))

    def decode(text):
        def one(m):
            idx = int(m.group(1).replace("\x02", "0").replace("\x03", "1"), 2) - 1
            if 0 <= idx < len(calls):
                c, k = calls[idx]
                return f"\x01{c}\x02{k}\x04"
            return m.group(0)
        return re.sub(r"\x01([\x02\x03]+)\x04", one, text)

    calls = [(decode(c), k) for c, k in calls]
    return calls, end, " / ".join(decode(x) for x in out.decode("utf-8", "replace").splitlines() if x.strip())


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("line")
    p.add_argument("--status", default="0,1")
    p.add_argument("--prints", action="append", default=[], metavar="CALL=TEXT")
    p.add_argument("--shell", default="bash")
    p.add_argument("--stdin", default="", help="what the line reads, as a hook does")
    p.add_argument("--most", type=int, default=40)
    p.add_argument("--timeout", type=float, default=5)
    a = p.parse_args()
    shell = shlex.split(a.shell)
    a.shell = [shutil.which(shell[0]) or sys.exit(f"no {shell[0]} here"), *shell[1:]]
    others = [int(s) for s in a.status.split(",") if int(s)]
    todo, ways, columns = [{}], [], []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        (tmp / "box").mkdir()
        line = prepare(a.line, tmp / "box")
        while todo and len(ways) < a.most:
            ends = todo.pop(0)
            calls, end, out = run(line, ends, tmp, a)
            before = dict(ends)
            for call in calls:
                if call not in before:
                    todo += [{**before, call: s} for s in others]
                    before[call] = 0
                if call not in columns:
                    columns.append(call)
            ways.append(({c: before[c] for c in calls}, end, out))
    names = "abcdefghijklmnopqrstuvwxyz"
    label = {c: names[k] if k < 26 else f"a{k}" for k, c in enumerate(columns)}

    def short(text):
        for call, n in sorted(columns, key=lambda c: (-len(c[0]), c[1])):       # the outer one of two calls first
            text = text.replace(f"\x01{call}\x02{n}\x04", f"<{label[call, n]}>")
        return text.replace(str(tmp / "run/a/b/c/d/e/f/g/work"), ".")
    for call, n in columns:
        print(f"{label[call, n]} = {short(call)[:150]}" + f"   (time {n})" * (n > 1))
    print("  ".join(label.values()) + "  the line ends with, and prints")
    for ran, end, out in sorted(ways, key=lambda w: [str(w[0].get(c, "-")).replace("-", "~") for c in columns]):
        print("  ".join(f"{ran.get(c, '-')!s:<{len(label[c])}}" for c in columns) + f"  {end}  {short(out)[:110]}".rstrip())
    print(f"{len(ways)} ways in {shlex.join([os.path.basename(a.shell[0]), *a.shell[1:]])}; - means: never ran" + f"; at least {len(todo)} more, see --most" * bool(todo))


if __name__ == "__main__":
    main()
