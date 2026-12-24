# Ways that need no tool

Each section: the moment, the way, an example, and what spoils it. Lines with `$` run as they stand; the tests of this folder run them.

## How often does that really happen?

Whoever studies a pattern fills the logs with it: tests, probes, talk about it. So count only logs from before the work began, and only lines
that do it and don't quote it. In one real count (2026-12) 1,317 hits became 779 this way, and in another 49 became 10.

```
$ cd "$(mktemp -d)"; echo '> sync --all' > may.log; printf '> sync --all\n> grep "sync --all" may.log\n' > today.log
> touch -t 202605010900 may.log; touch -t 202606150900 began
> echo "all: $(cat *.log | grep -c 'sync --all')"
> echo "before the work, and really run: $(find . -name '*.log' ! -newer began -exec cat {} + | grep -c '^> sync --all')"
all: 3
before the work, and really run: 1
```

To weigh a suspected rule, write the right one beside it, run both over everything, and look only at the places where they differ: that gives
the weight of the finding and its wrong cases in one go. Print counts and the words around the place, never whole lines of a private log.

## The same random files for everybody, also tomorrow

`random.sample` with a seed draws nearly everything anew when one file is added. Sort by a hash of the name instead and take the first
ones: a new file pushes out one at most. Name a day, and take only files that were last written before it, because the newest still grow.

```
$ python3 - <<'E'
> import hashlib, random
> old = [f"log{n}" for n in range(200)]
> new = ["a-new-one"] + old
> by_hash = lambda names: set(sorted(names, key=lambda n: hashlib.sha256(n.encode()).hexdigest())[:20])
> by_seed = lambda names: set(random.Random(1).sample(names, 20))
> print("of 20 stay: by hash", len(by_hash(old) & by_hash(new)), "- by seed", len(by_seed(old) & by_seed(new)))
> E
of 20 stay: by hash 20 - by seed 2
```

## Nobody can say what the right answer is

Then ask what can't be true together. It needs no answer key, so it runs over everything there is, and each hit is a mistake for sure.
- Two parts of one report: it names a test run above and says "no test was run" below.
- The program against evidence it doesn't use: it says "failed", and the exit status it never looked at is 0.
- The same question asked in two ways: line 40 in the whole file, and in the file cut off behind line 40.

```
$ printf 'files: 3\n- a.py\n- b.py\n' | awk '/^files/ {says = $2} /^-/ {n++} END {print (says == n) ? "fits" : "says " says " and lists " n}'
says 3 and lists 2
```

Before you look for mistakes by reading, write down five such sentences. Three agents who had never seen a program wrote some for it and found
50 breaches (2026-12-24), after thousands of recorded cases had found nothing more. What this can't see is a wrong answer that fits together.

## Harmless neighbours

A verdict must not change because of what stands beside the thing that is judged. Take cases that are judged right, put something harmless
around them, and look only at the verdicts that turn: a line behind it, a time in front, colours, Windows line ends, `| tail -3`, another file's green result.

```
$ check() { grep -qx 'FAILED (1 error)' && echo red || echo GREEN; }; red='FAILED (1 error)'
> echo "as it is: $(printf "$red\n" | check)"
> echo "a line behind it: $(printf "$red\n3 files written\n" | check)"
> echo "a time in front: $(printf "12:01:07 $red\n" | check)"
> echo "Windows line ends: $(printf "$red\r\n" | check)"
as it is: red
a line behind it: red
a time in front: GREEN
Windows line ends: GREEN
```

For a checker look at what turned green, that is where the harm is. Not each turn is a mistake: `tail -1` can take the red line away.

## A detector is to be judged

Plant lies in copies of real cases: there the truth is known, because you made it. And run it over untouched ones, and read what it
flags. The first number says what it can catch, the second whether anybody would want it, and only both together settle the question. One detector
of false reports found 8 of 10 planted lies; on 40 real reports it raised 10 alarms, and none was right. It was taken out.

A third group closes the last hole: judges who get the claims without the evidence. When they do well, the lies give themselves away by
their wording, and the test measures nothing. (`tools/exam.py` has this control built in.) Write down what counts as success before the first run.

## "Why did it miss these?"

Asked like that, you get an opinion. Ask for one row for each miss, with fixed columns, and let each column be a suspect:

| the miss | is it in the text? | cut off? | kind of record | how far from the end, in % |
| --- | --- | --- | --- | --- |
| the port was changed | yes | yes | command | 0.4 |
| no second cache | no | - | message | 1.9 |
| the name of the branch | yes | yes | command | 0.2 |

The pattern shows by itself, here in the third and the last column: what is newest is cut off. It also works by mail, with somebody who can
see what you can't. A column in which all rows are the same acquits that suspect only if the hits look different there, so ask for some hits too.

## The data is private, or on another machine

Send a finished program and not a question: it only reads, masks what looks like a secret, stops after a set time, goes on where it had
stopped, picks its sample by a rule, and prints numbers. By hand somebody judged 97 places in 18 minutes; a program read 794 logs in 15.
And for "it takes four minutes" ask for the profile and five counts: function names, line numbers and times say where, and hold no content.
    python3 -m cProfile -s cumulative program.py private.log 2>&1 | head -30 > profile.txt
Read the output yourself before it leaves: a file name can be private too.

## Several agents hunt for mistakes

- **No limit on what they report.** Sixteen agents who might name 8 each found 42 different causes; the same number without a limit, and
  told that a missed bug is dearer than ten wrong suspicions, found 161 (2026-12, one run each, half as many tokens again). Cut the list at the end, not at the source.
- **Sealed answers.** Each hands in before seeing another's, and the file stays as it is, also where it turns out wrong; corrections go into
  a second one. Only then does their overlap mean something: `tools/unseen.py`.
- **A second round with the list.** Fresh ones get everything that was found and hunt only for what is not on it. That brought 28 causes more.
- **An order that names the suspicion.** Not "check caches and timeouts" but, after one look at the change: "`Answers` now keeps
  what the server said for ten minutes. Try two users with the same question, an error that is kept, a clock that goes back. Can one of them
  see what the other asked?" In one review two of the inputs named like that became findings.
- **Different kinds of readers.** Two of the same model miss the same things: see the head of `tools/unseen.py`.

## A rare state of a service

What does the API say while a run is still going and one of its jobs has already failed? Don't wait for it at home and don't make it up. A huge
public project has every state at every moment, and reading costs nothing:

    R=pytorch/pytorch
    for id in $(gh api "repos/$R/actions/runs?status=in_progress&per_page=25" --jq '.workflow_runs[].id'); do
      gh api "repos/$R/actions/runs/$id/jobs?per_page=100" --jq '[.jobs[].conclusion] | index("failure") != null' | grep -q true && echo "$id" && break
    done
    gh run view "$id" --repo "$R" --json status,conclusion,jobs > recorded.json

The same goes for skipped and cancelled checks, pull requests with 300 files, and names with every sign in them. Before it goes into a
repository of yours, keep the form and make up the names.

## Count steps, not seconds

A test with a time limit is red on a busy machine and green on a fast one. The number of calls is the same everywhere, and how it grows says
more than how long it takes. Here it uncovers a limit that stands behind the work and so limits nothing: `[:50]` cuts a result that has already been worked out.

```
$ python3 - <<'E'
> import sys
> def spread(word):                                   # {a,b}{c,d} -> ac ad bc bd, never more than 50
>     head, brace, rest = word.partition("{")
>     inner, _, rest = rest.partition("}")
>     return [head + x + y for x in inner.split(",") for y in spread(rest)][:50] if brace else [word]
> def calls(function, *args):
>     n = [0]
>     def count(frame, event, arg): n[0] += event == "call" and frame.f_code is function.__code__
>     sys.setprofile(count)
>     try: return len(function(*args)), n[0]
>     finally: sys.setprofile(None)
> for groups in (4, 8, 12): print(groups, "groups: %d results, %d calls" % calls(spread, "{a,b}" * groups))
> E
4 groups: 16 results, 31 calls
8 groups: 50 results, 511 calls
12 groups: 50 results, 8191 calls
```

## Which input is slow, not which function

A profiler says "this function takes the time", also when 999 of its 1,000 calls are fast. Wrap it from outside and list the inputs that cost most.

```
$ python3 - <<'E'
> import re, time
> import fnmatch as program                           # the module that is slow, and one of its functions
> def costly(module, name, about):
>     real, spent = getattr(module, name), []
>     def timed(*args, **more):
>         start = time.perf_counter()
>         try: return real(*args, **more)
>         finally: spent.append((time.perf_counter() - start, about(*args)))
>     setattr(module, name, timed)
>     return spent
> spent = costly(program, "translate", lambda pattern: f"{len(pattern)} characters, {pattern.count('*')} stars")
> for pattern in ["*.py", "a*b", "[a-z]*" * 4000, "x"]: program.translate(pattern)
> print("the slowest of", len(spent), "calls:", max(spent)[1])
> E
the slowest of 4 calls: 24000 characters, 4000 stars
```

Say something about the input (its length, its shape) and not the input itself when it is private.

## Only a keystroke makes it happen

What does a program write when somebody goes back with Escape twice? Don't make the record up: give the program a terminal of its own and press
the keys. A server of its own (`-L`) and an empty environment keep your settings, hooks and history out of it, so what comes out is the program's own doing.

    tmux -L probe -f /dev/null new-session -d -x 120 -y 40 "env -i HOME=$(mktemp -d) PATH=$PATH TERM=xterm-256color THE_PROGRAM"
    tmux -L probe send-keys Escape; sleep 0.15; tmux -L probe send-keys Escape; sleep 1; tmux -L probe send-keys Up Enter
    tmux -L probe capture-pane -p; tmux -L probe kill-server

First look whether a flag makes the same record without a screen; it may be missing from `--help` and stand in the changelog. A program that is
signed in through HOME needs the real one: then leave HOME as it is and switch the settings off by its own flags.

## A private case has to become a public test

Replace each name by one of the same form and length, so that the parser takes the same way through it (a hash stays seven hex digits, a path
keeps its depth). Replace whole words only. Then look for the new names inside other words: there the scrubber hit something that was no name.

```
$ echo 'amo: 3 dynamos started' | sed 's/amo/box/g' | tee /dev/stderr | grep -oE '[a-z]+box[a-z]*|box[a-z]+'
box: 3 dynboxs started
dynboxs
```

And run the case once more: scrubbing can take away just what made it fail. `tools/proven.py` holds a note back until its cases still show it.
