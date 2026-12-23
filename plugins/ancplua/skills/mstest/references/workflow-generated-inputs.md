# Test inputs nobody chose

Rows check the inputs you thought of. For code that reads what others write (a parser, a serializer, a protocol
endpoint, a Roslyn analyzer), add one test that generates inputs and checks what must hold for each of them. The idea
is fuzzing; it runs in the ordinary suite and needs no other tool. How it paid off: one author's
libraries got 161 issues in three weeks from SharpFuzz and libFuzzer and, for 25 of them, from seeded tests in the
suite like the one here
([meziantou.net, 2026-12-07](https://www.meziantou.net/fuzzing-dotnet-libraries-with-sharpfuzz.htm)), and the test below
found two security rules in ANcpLua/Ward blind to a pair of parentheses in its first 90 seconds (2026-12-23).

## What must hold

The check decides what the test can find. "It does not throw" is the weakest one and still worth having; list the
exceptions the code documents for bad input and count every other one as a defect. Stronger ones, each with a case
that found something:

| Check | Example |
| --- | --- |
| There and back | Write what was parsed and parse it again: both values are equal. |
| Two ways agree | String against stream overload, fast path against slow path, one thread against many, your answer against a reference. |
| A change that means nothing changes nothing | Comments, whitespace, parentheses, the order of keys. |
| The output is usable | A message is one line, a span lies in the text, a suggested fix compiles. |
| Limits | An answer within a time, an allocation in proportion to the input. |

## The test

- Start from real inputs: the literals of the other tests, a conformance suite, recorded bodies. Embedding the test
  project's own `*.cs` files and reading their string literals gives them without a second copy.
- Change them the way the format is built (swap, drop, double or wrap a node), now and then as raw text. Random bytes
  mostly end at the first check.
- Keep what the code accepts and what reached something new, and go on from there. In Ward this raised the cases that
  compile from 7 % to 23 %; a coverage-guided fuzzer does the same with branches.
- In the suite, run a fixed seed for a few seconds, so a red run is about the change. Read a seed, a duration and an
  output folder from environment variables for a longer round, and run one with a new seed after changing the code.
- Write each input to the output folder before it runs: a stack overflow ends the process, and the file stays. For
  text, write its UTF-16 as it is, `File.WriteAllBytes(path, MemoryMarshal.AsBytes(input.AsSpan()).ToArray())`: on half
  a surrogate pair `File.WriteAllText` throws, and `Encoding.UTF8.GetBytes` puts U+FFFD in its place, so the file would
  no longer hold the input that failed.
- Give each case a deadline and report one finding per signature (kind, rule, top frame) with its input.
- Run a dependency's part on its own first where it can fail too, such as the compiler before the analyzer.

## Whether it tests anything

A generated test that is green may have checked nothing. Count what it did and assert on the count: how many inputs
were accepted, how often the interesting check ran. Ward's first version was green after 8,861 cases, of which 25 had
reached the check that a fix compiles.

Each finding becomes a row of an ordinary test, as small as it still fails. Take the fix out and see the row fail
before you keep it: one of Ward's six rows passed either way, because it was shortened past the defect.

## SharpFuzz

Coverage guidance goes deeper into a large format. SharpFuzz instruments your assemblies (not the framework or
Roslyn), and `libfuzzer-dotnet` drives them. Its releases hold drivers for Linux and Windows (v2025.05.02, read
2026-12-23) and none for macOS, where a saved input can only be replayed. It is worth its workflow for a format with many branches, once the test in
the suite stops finding anything.
