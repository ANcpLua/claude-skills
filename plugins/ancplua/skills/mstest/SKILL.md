---
name: mstest
description: "Use when writing, running, reviewing or troubleshooting MSTest tests on Microsoft.Testing.Platform (MSTest.Sdk 4.5.3 / MTP 2.5.3): creating or fixing a test project, `dotnet test` selection, `--filter`, `--treenode-filter`, `--filter-uid`, TRX/coverage, zero tests discovered, a test that hangs, fuzzing and generated inputs, `testconfig.json`, lifecycle and fixtures (AssemblyInitialize, ClassInitialize, TestInitialize, cleanup order), `[DataRow]`/`[DynamicData]`/`TestDataRow`/`ITestDataSource`, row names (`DisplayName`, `ArgumentsDisplayName`), parallelism, retries and timeouts, custom test attributes, test-quality/gap/smell reviews, proving that a test catches its bug, Stryker.NET mutation testing, source-generated or Native AOT tests, moving to MSTest 5, and diagnostics like `MSTEST0049`, `MSTEST0074`-`MSTEST0076`, `MSTEST0087`-`MSTEST0089`, `MSTESTEXP`, `TPEXP` and `AOTSG` generator warnings. For choosing or replacing a built-in assertion use mstest-assertions; for a package's API by version use ref."
---

# Native MSTest testing

Handle the requested testing task using the consumer's resolved MSTest and
Microsoft.Testing.Platform APIs. This skill owns its references, inspection
script and executable fixtures; they work without another skill.

The checked [native stack](references/native-stack.md) is MSTest.Sdk/MSTest
4.5.3, MTP 2.5.3 and the SDK `Default` extension profile (`TrxReport` and
`CodeCoverage`). Preserve the
consumer's pins and runner unless a migration is requested. A conceptual
question needs no project creation or restore; a review stays read-only.

Without a shell or without `scripts/` and `assets/` (Gemini Web gets neither), nothing here can be inspected or run.
Answer from the dated statements in these pages or from testfx's `PublicAPI.*.txt` at the release tag, say what is
unchecked, and give the person the command that would settle it.

## What a test is for

A test is worth the bug it catches. Before writing one, name the wrong behavior that
would turn it red, and test that. A test that no such bug turns red is worthless, also
when it is green and adds coverage: change it until it catches one, or leave it out.
In a review, name such a test and the bug it lets through.

Green says little by itself: on 2026-12-23 one green test ran 17 of the 18 places where
Stryker.NET had put a bug into a small limit class, and noticed 6 of them.

## Select the requested workflow

1. Identify the requested outcome and its boundary. Read the consumer's project
   instructions, SDK/package pins and test entrypoint when implementation or
   execution is requested. Use [version resolution](references/version-resolution.md)
   and [the inspector](scripts/inspect_mstest.py) when its API evidence is unclear.
2. Read the matching workflow or topic reference below and only what the task
   needs. A command-only answer does not authorize execution; a review does not
   authorize edits or a suite-wide audit. A mutation run in a copy leaves the checkout
   as it is, so a review of a few tests can use one.
3. For changes, verify the observable outcome through the normal repository
   entrypoint. Preserve required failures, cleanup and data-row identity.
   Report static findings, executed results and unresolved limits separately.

| Requested task | Read |
| --- | --- |
| Version/SDK pins, declared APIs, `MSTESTEXP` / `TPEXP` or obsolete checks | [Version & API resolution](references/version-resolution.md) |
| Write or fix tests, boundaries, scopes, or project/solution/CI inclusion | [Test implementation](references/workflow-writing-tests.md), [Project discovery](references/test-projects.md) |
| Fuzzing, generated inputs, properties and round trips for a parser, serializer, endpoint or analyzer | [Generated inputs](references/workflow-generated-inputs.md) |
| A test or test run that hangs | [Hang dumps](references/workflow-run-tests.md#a-test-that-hangs) |
| Run or discover tests, `--filter` / `--treenode-filter` / `--filter-uid`, TRX/coverage, zero tests | [Native MTP execution](references/workflow-run-tests.md) |
| `[DataRow]`, `[DynamicData]`, `ITestDataSource`, `TestDataRow<T>`, `ArgumentsDisplayName` | [Data providers](references/data.md) |
| Lifecycle hooks, `TestContext`, `[ResourceLock]`, parallel state, optional hosting | [Lifecycle and cleanup](references/lifecycle.md) |
| Custom `TestMethodAttribute`/`TestClassAttribute`, `TestContext.Current`, conditions, retries, `ITestFilter` | [Execution policies](references/execution.md), [Extension design](references/workflow-extensions.md) |
| Review tests: correctness, assertion strength, formal test smells, outcomes the suite would miss, evidence for a change, flakiness, maintainability | [Test review](references/workflow-test-review.md) |
| `EnableMSTestSourceGeneration`, `AOTSG`, MTP host layers, trimming or published Native AOT tests | [Native verification](references/workflow-native-aot.md) |
| Prepare for or move to MSTest 5.0 / MTP 3.0 | [Version notes](references/version-notes.md#500-and-mtp-300-not-released) |

## A test that counts has been red

Where a miss is expensive (money and limits, deletion, access, a bug that must not
come back), put the bug the test is for into the code once and see that test turn
red. If it stays green, it proves nothing about that bug: change the test.

Where the skill `probes` is installed, one call does the steps below. On the Mac:

```sh
python3 -B ~/.claude/skills/probes/tools/bites.py . --bug src/Shop/MonthlyLimit.cs '<= max' '< max' \
  -- dotnet test --filter 'FullyQualifiedName~MonthlyLimitTests'
```

By hand, do this in a worktree or copy outside the checkout, because other sessions build from
the checkout, and remove it afterwards with its build output. On macOS enter a copy under
`/tmp` or from `mktemp -d` with `cd "$(pwd -P)"`: both are links, and started from there the
.NET 11.0.100 and 11.0.101 SDKs build two spellings of the path, so every test is red with
`Could not load file or assembly`, exit 2, for code that is right (dotnet/msbuild issue 15801,
open on 2026-12-23). The code as it is passes there first. Then read which test failed: with
`dotnet test` on MTP 2.5.3 a red run can also be exit 1, the changed code doesn't compile,
or exit 8, the filter matched no test (run 2026-12-23).

For a whole class, Stryker.NET does this with every small change it knows. Run it in the
copy too, on a solution of two projects, the one with the class and its unit tests. Given the
whole solution it mutates every project and first runs every test, integration tests included:

```sh
dotnet new sln -n one
dotnet sln one.slnx add --include-references false src/Shop/Shop.csproj tests/Shop.UnitTests/Shop.UnitTests.csproj
dnx --yes dotnet-stryker --solution one.slnx --test-runner mtp --mutate '**/MonthlyLimit.cs' \
  --test-case-filter 'FullyQualifiedName~MonthlyLimitTests' -c 1 -r json -O stryker
jq -r '.files | to_entries[] | .key as $file | .value.mutants[] | select(.status == "Survived" or .status == "NoCoverage")
  | "\(.status) \($file):\(.location.start.line) \(.replacement)"' stryker/reports/mutation-report.json
```

Each line it prints is a bug these tests let through. Mutation testing has no end of its own,
so give it one: this class, and for each line the question whom the bug would hurt. If
somebody, add the case that catches it; if nobody, or if the change makes no difference
(`x * 1` to `x / 1`), say so and leave it. Run it once more, and that is it. The score is no goal.

Stryker 5.3.0 calls its MTP runner a preview (checked 2027-01-01, MSTest 4.5.3):

- Without `--test-runner mtp` it looks for VSTest and finds no test host.
- With more than one worker it can report caught bugs as survivors (stryker-net issue 3832, open), hence `-c 1`.
  Around a static field one worker errs too, in both directions (issue 4018, open): put those bugs in by hand.
- With `hangdump`, `crashdump`, `coverage` or `report-trx` under `commandLineOptions` in `testconfig.json`,
  or with its section `environmentVariables`, it waits for the list of tests without end: the tests run in a
  child process, and Stryker talks to the parent (stryker-net pull request 4158, open, turns the wait into a
  message). Take the section and all entries of these extensions out of the copy, because `hangdump-timeout`
  alone keeps the tests from starting, and set the variables in the shell. Options in the project file
  (`TestingPlatformCommandLineArguments`) reach `dotnet test`, not Stryker.

## Evidence and API boundaries

Read a signature from the package itself, not from memory: `ref api MSTest.TestFramework <version>
--type '<type glob>'` lists the declared API of the resolved version, and `--since <older version>`
lists what changed ([version resolution](references/version-resolution.md)). [Modern examples](references/modern-apis.md),
[anti-patterns](references/antipatterns.md), [version notes](references/version-notes.md), and
[source routes](references/sources.md) provide dated behavior, analyzer diagnostics, and upstream
references. Installed packages and matching sources control consumer-specific claims.

Built-in assertion API selection should preserve the intended equality, identity,
ordering and exception contract. [Assertion guidance](references/assertions.md)
covers reusable `Assert.That` domain assertions; the separately installable
`mstest-assertions` skill provides detailed built-in corrections when that is the
requested task. Neither skill requires the other to complete its own workflow.

Do not copy another framework's fixture or parallelism rules. Required observation
and cleanup failures remain failures. Preserve absent results, cancellation and
resource ownership rather than weakening checks until a run succeeds.

For an isolated API inventory, from this skill directory:

```sh
python3 scripts/inspect_mstest.py --project /path/to/Tests.csproj
```

For a runtime-specific investigation, pass `--property RuntimeIdentifier=<rid>`.
Restore that framework/RID target if the inspector reports it missing with exit 2.
If the inspector reports a missing selected DLL, restore the affected package into a
complete cache before using its API evidence. XML documentation is optional.

The inspector does not upgrade or edit the consumer. For runner, host-disposal
or published AOT proof, use [the capability verifier](references/executable-evidence.md)
with explicit versions. A managed pass does not establish Native AOT support.
