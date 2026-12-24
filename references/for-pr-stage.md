# What `pr-stage` could take over

Findings of the five readers that belong into `pr-stage` (its command, its `scripts/review_workflow.py`, or its two references: "cookbook" is
`probe-cookbook.md`, "methodology" is `recall-methodology.md`). Nothing has been changed there. Line numbers are those of the dotfiles at
b9b1436, 2026-12-24. The reports are named by the first eight characters of their id, with the number of the finding:
`5dbf6f23`, `af2ab10d`, `cb45cdd4`, `cf2781bf`, `f336239d`.

## A mistake in it today

1. **After a refresh, comments go to the lines of the old head.** `review_workflow.py` verifies the findings, then lets `refresh` exchange `head/`
   (line 374), keeps `"line": x["line"]` (426) and builds the comments for the new commit. Take a piece of code from each finding's evidence,
   look for it in the new `head/`, set the new line, and mark the finding when the piece is gone. (`cf2781bf` 4; the idea also in `af2ab10d` 11)
2. **The skill calls the workflow "ready-to-run", and it never ran as a whole.** Say in `SKILL.md` that it has only been checked in parts, or
   run it once with `max_findings: 5`. (`cf2781bf` 9)

## In the command

3. **`findings`: ask the findings again.** Give each finding `anchor`, `show`, `wrong` and `right` (the form of `tools/recheck.py`), and print for
   each version HOLDS, GONE or UNCLEAR, the line now, and whether it lies in a hunk. `payload` then takes the line from the anchor and not from
   the reviewer. (`5dbf6f23` 1, `cb45cdd4` 10)
4. **`probe --replay --worse checker|program`.** `SAME`, `FIXED`, `STILL-DIFF` and `NEW-DIFF` don't say which direction does harm; keep only the
   lines that got worse, as `tools/worse.py` does. Around it a `watch` that runs all probes after each push and mails that list, until the
   merge: in the review it came from, 469 differing lines became 21. (`5dbf6f23` 2, `cb45cdd4` 10)
5. **`probe --why FUNCTION`.** Print the line from which the function returned, the value and the locals (`tools/whodecided.py` in a side's
   folder). `--profile` tells where the time goes and not who decided. (`cb45cdd4` 2, `af2ab10d` 4, `5dbf6f23` 7)
6. **`probe --swap OLD NEW`.** One replacement that has to hit exactly once, tried on a copy, without a folder of its own for each variant as
   `--overlay` needs. For several suspects at once name `tools/ablate.py`. (`af2ab10d` 5, `cb45cdd4` 3, `f336239d` 7)
7. **`regex-bench`: a dict printed on one line among the inputs, and expressions built at run time.** Three patterns that come out as OK today
   turn to TIMEOUT or SLOW with that one line added; another reader's pattern was called slow without it, so try yours first. For expressions
   that stand in no source file name `tools/slowre.py`. (`cf2781bf` 3, `af2ab10d` 8; the other view: `f336239d`, "Checked and rejected")
8. **`doc-check`: does the program still print what the manual quotes?** Take each quoted output of three words or more and look for its word
   pairs in the strings of the program; print the ones it hardly knows as candidates, never as mistakes. In two trials 3 of 46 and 16 of 60 were
   left to look at, and none that was looked at was wrong. (`5dbf6f23` 6, `cb45cdd4` 13)
9. **Every check says what it left out.** `0 regexes` about a commit with 1,085 new lines of Python came from a filter on the file ending
   (mended since); `0 hits in 4 files, 3 not read` would have shown it at once. (`5dbf6f23` 8)
10. **`fuzz` names the smallest input for each kind of crash and not the first.** With 3,000 random inputs the shortest is nearly minimal already,
    so nobody has to cut it down. (`5dbf6f23` 5)
11. **`pitfalls`: a cut behind the recursion.** A function that calls itself inside a list which is then cut with `[:N]` does all the work and
    throws it away; sixteen pairs of braces cost 65,536 results to return 50. (`cb45cdd4` 7)
12. **`leaks`: look inside words after a replacement.** A scrubber that swaps a name also hits it in longer words; search the new names with
    letters around them. (`af2ab10d` 15)

## In the workflow

13. **No "up to 8 candidates" for each angle** (line 272 and methodology, Phase 1). The same number of agents found 161 causes without the limit
    and 42 with it; the limit for the final list can stay. (`f336239d` 3)
14. **Keep the overlap and print the estimate.** `_dedup_candidates` (86) keeps one `from_angle` and throws away who else had it; collect the set,
    and say after Phase 1 how much is probably still out (`tools/unseen.py`), with its warning that angles which look for different things make it
    too high and readers of one model too low. (`5dbf6f23` 4, `af2ab10d` 1, `cb45cdd4` 1; the warning `f336239d` 2)
15. **A scout before the angles.** One agent reads `ast-diff` and `slices` and writes three to six suspicions with line ranges and inputs into
    each angle's order. Today every pull request gets the same text. (`cf2781bf` 6)

## In the cookbook and the methodology

16. **Real-tool ground truth (cookbook 2): stand-ins on PATH.** The real shell runs the line and the tools are harmless scripts that end as told;
    name `tools/standins.py`. (`5dbf6f23` 3, `af2ab10d` 2, `cf2781bf` 1)
17. **Rare outputs (cookbook 2): a project that always has them.** For a run that is going while a job has failed ask a huge public repository;
    the loop stands in [ways.md](ways.md#a-rare-state-of-a-service). (`cb45cdd4` 9)
18. **"Checked, nothing found" (methodology, line 24) names the planted case that the same check did find.** Without it the note is where an
    untested zero gets in; `tools/witness.py` does it for searches and scans. (`cb45cdd4` 5, `af2ab10d` 7, `f336239d` 7, `5dbf6f23` 8)
19. **How common is it (cookbook 11, methodology 38): only logs from before the work began, and no command that merely quotes.** The plain count was
    up to five times too high. Take the sample by a hash of the name, since every n-th file shifts with each new one. (`af2ab10d` 9 and 13,
    `cb45cdd4` 8, `f336239d` 8)
20. **Weigh a finding with the right rule beside the suspected one** (methodology, Phase 2). Run both over the real corpus and look only where
    they differ. (`5dbf6f23` 9)
21. **Which input is slow (cookbook 6), and steps in place of seconds.** Wrap one function and list its costliest inputs; count calls when a test
    has to hold on a busy machine. Both stand in [ways.md](ways.md#count-steps-not-seconds). (`f336239d` 9, `cb45cdd4` 7)
22. **A long output that is judged wrong: each line alone in front of the good end.** Leaving out one line at a time finds nothing when two are
    guilty; name `tools/culprit.py`. (`5dbf6f23` 5, `cb45cdd4` 6, `af2ab10d` 14)
23. **A copy that talks as one more side.** `--overlay` is meant for a mend, but a copy with prints in it answers "why" with the same probe.
    (`cf2781bf` 7)
24. **Ask for misses as a table whose columns are the suspects**, and for a private log ask for the profile and five counts. (`af2ab10d` 12 and 17)
