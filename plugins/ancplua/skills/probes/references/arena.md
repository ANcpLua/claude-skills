# Let two ways of working compete

The moment: two settings, prompts, tools or habits, and both have their believers. The examples are from one fight
(2027-01-01, 34 minutes, 6 million tokens): is a long agent chat better packed once, at a million tokens, or four times, at about 267,000? A draw.

## Before anything runs

- **Say what you would change for each outcome.** If it is nothing, don't fight. Then look into the logs you have: the largest difference stood
  in the usage of the old chat and needed no run. Packed once, it had carried 143 million tokens along; packed four times it would be 36 to
  40 million by calculation.
- **Write the truth down first**: from one source, all of it, before you see what either side makes, with a hash of the file.
- **Draw the line between right and partly for each question**, and let the question ask for everything that the key wants. One key here
  wanted a reason that stood only in a screenshot, and the question didn't ask for one. That point decided whether the fight was over.
- **Fix the rule for winning in numbers, then try it on results you make up**, counted strictly and mildly. If the winner changes, the
  rule isn't finished. Here 7 of 8 old points were needed. The late side, packed once, had 6 right and 2 partly, the early side 6 right and 1 partly:

```
$ printf 'late 6 2\nearly 6 1\n' | awk '{print $1 ": strict " $2 ", mild " $2 + $3}'
late: strict 6, mild 8
early: strict 6, mild 7
```

- **Help for one is help for both.** Only the early side was allowed to look into its log. Given the same afterwards, the late one stayed
  at 6 of 8: it won one point and lost another. That could not be known before.
- **Measure one thing that each side claims to be best at**, and make it hard enough. Six planted bugs were named by both in every round, so
  that half of the fight said nothing. Try the task on one side first: full marks mean a harder one.
- **Don't tell them that they compete**, unless they hunt bugs in code: on plans that sentence brought wrong claims (`competitive-review`).

## While it runs

- **Look at what arrived, not at what you sent.** All 1,549 old records stood in both files. Yet each later packing read 34,000 to 42,000 tokens
  less than summary, tools and new lines come to, probably the agent's own thinking. Only the API's count showed it. Write down what you
  expect for every step, not only for the first.
- **Send a planted right and a planted wrong answer through the judge** before the first real one. Plant a half right one too: there the trouble was.
- **Say before the start what makes a round invalid, and keep the error text.** One packing failed without a word, so its round fell out,
  and of two rounds one was left. A repeated step mends the chat, not the round.
- **Take turns**, so that a hot or busy machine hits both. Seconds from such an hour are no result.

## Reading the result

- **Repeat the run, not only the grading.** The same texts, read again by fresh readers, gave 6 of 8 three times and 5 once. That is the noise of
  readers and judge. How much one packing differs from the next, only new packings show.
- **Read the answers that decide by hand**, both sides next to each other. Here the judge took a loose reason from one side as right, and
  called it partly in another reading of the same text. A point that hangs on the wording of the reader belongs to nobody.
- **"Unknown" from the row that gets nothing is weak proof** when its order says "don't guess", as `tools/exam.py` tells every reader. Where a
  question can be answered by yes or no, let one more reader guess.
- **A draw leaves things as they are.** It says "not shown", not "the same": one chat, one valid round, one kind of question.
- **Stop when the rule can't be met any more**, and say how many valid rounds that took.
- **What the loser did best goes to the winner**, one change for each line, with an owner. Numbers outside the rule are named apart.
- **Let somebody who wasn't there count again**, from the raw answers, with the order to refute it.
