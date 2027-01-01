# probes

Small tools that tell whether a check, a review, a parser or a claim is right. They come out of real work of coding agents: on 2026-12-24 five readers
went through old chats and wrote down the clever techniques in them. What several of them had found on their own, and what works outside the
project it was made for, was built again here, with made-up examples.

## One of them, to get the idea

What happens when the tests are red?

```
$ python3 tools/standins.py 'export REPORT=$(pytest -q) && git push'
a = pytest -q
b = git push
a  b  the line ends with, and prints
0  0  0  <b>
0  1  1  <b>
1  0  0  <b>
1  1  1  <b>
4 ways in bash; - means: never ran
```

It pushes. `export` ends well, whatever the command inside did, and no reviewer has to know that: a real bash ran the line four times, with
harmless scripts in the place of `pytest` and `git`. Without `export` there are three ways, and with red tests nothing is pushed.

## All of them

| Tool | The question it answers | Found by |
| --- | --- | --- |
| `witness` | The check says 0. In which files can it see anything at all? | 4 of 5 |
| `bites` | The tests are green. Would they notice the bug they are there for? | see below |
| `unseen` | Several people looked. About how much did nobody find? *Was nur einer sieht, verrät, was keiner sieht.* | 5 of 5 |
| `recheck` | The code moved. Which findings of the review still hold, and where? | 4 of 5 |
| `worse` | Two versions differ in 400 lines. Which of them got worse? | 2 of 5 |
| `standins` | What does this line of shell run, in every way it can go? | 3 of 5 |
| `ablate` | Two rules are suspected. Which one is it, and what does a mend break? | 4 of 5 |
| `whodecided` | Which `return` gave this answer, and what did it know? | 3 of 5 |
| `culprit` | Which words in these 200 lines turn the verdict? | 3 of 5 |
| `needless` | Which part of this regular expression does no test need? | 1 of 5 |
| `slowre` | Which expression can be made to hang, and by what line? | 2 of 5 |
| `exam` | What does somebody know who has only this summary? | 2 of 5 |
| `restore` | The file is gone. Can the session log write it again? | 1 of 5 |
| `proven` | Does this note still print what it says? Then send it. | 1 of 5 |

`bites` is what was good about `fertig`, a program of its own from 2026-12-22 that kept such bugs as rules and stood before each push. The gate helped
nobody and went after a day. The one question stayed.

Each is one file in `tools/`, Python 3.9 or newer without packages, to be copied anywhere. The top of the file says how it works, when it
misleads, and what it said on a case where it had to say no.

## The rest

- `SKILL.md` is the index for an agent, sorted by the moment and not by the tool. The plugin `ancplua` of `ANcpLua/claude-skills` brings this
  folder as the skill `probes`, and a plain copy of the folder works too. Until 2026-12-27 it was a repository of its own, `ANcpLua/probes`.
- `references/ways.md`: thirteen ways of working that need no tool. `references/arena.md`: how to let two ways of working compete.
  `references/for-pr-stage.md`: what the review tool `pr-stage` could take over.
- `examples/`: small made-up inputs, so that every example runs as it stands.
- `python3 -m unittest discover -s tests` tries each tool on a yes and on a no, and runs every example in every text here: about 20 seconds, no network.

## A new one

It earns its place when it proves something that reading can't, serves more than one repository, and stays small. Write its head first:
what it proves, how, when it misleads, one example that runs, and what it said when the answer was no. Then put its moment into `SKILL.md`. Nothing from a
real session goes in: make the example up, `tests/` looks for paths, addresses and tokens.
