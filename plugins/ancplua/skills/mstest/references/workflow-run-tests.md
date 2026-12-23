# Run native MSTest tests

Use the repository's test entrypoint and its resolved native MTP configuration.
The [checked stack](native-stack.md) is
MSTest.Sdk 4.5.3 / MTP 2.5.3 with the SDK `Default` extension profile.
Inspect the selected project's SDK, imported settings and restored packages,
the effective `global.json`, and actual .NET SDK. Native `dotnet test` requires
.NET 10+ and `test.runner` set to `Microsoft.Testing.Platform`; SDK 11 also reads
`DOTNET_TEST_RUNNER`, which overrides `global.json`, so check the environment and CI.
If the repository selects VSTest, report the mismatch; do not add a bridge,
switch runners or upgrade packages to satisfy an execution request. MSTest 4.4+
MTP integration dropped `VSTestBridge` (checked through 4.5.3); do not
reintroduce it from older examples, and match CLI, adapter, and extension
versions when a consumer fails before executing test bodies.

For a command-only question, return the command without running it. For a run,
select the smallest requested project, solution or test set. Preserve a working
repository wrapper and CI entrypoint. With native .NET 10+ MTP, use:

```sh
dotnet test --project Tests.csproj
dotnet test --solution Tests.slnx
dotnet test --project Tests.csproj --help
dotnet test --project Tests.csproj --list-tests
dotnet test --project Tests.csproj --filter 'FullyQualifiedName~ExampleTests'
dotnet test --project Tests.csproj --report-trx --results-directory TestResults
dotnet test --project Tests.csproj --coverage --coverage-output-format cobertura
```

Replace sample paths and filters with the actual scope. MSTest's `--filter`
supports `FullyQualifiedName`, `Name`, `ClassName`, `TestCategory` and `Priority`, with
`=`, `!=`, `~`, `!~`, `&`, `|` and parentheses. Quote the whole expression;
verify which methods/data rows matched. Do not borrow another framework's
filter flags (for example xUnit's `--filter-method`). `ClassName` uses the
namespace-qualified class name, for example
`--filter 'ClassName=Example.Tests.ExampleTests'`. MTP also provides
`--treenode-filter` for hierarchical tree-pattern matching and `--filter-uid`
for targeting exact `TestNodeUid`s discovered with `--list-tests json`; starting
in MTP 2.3.0, `--filter-uid` and `--treenode-filter` cannot be combined
(Microsoft Learn, checked 2026-12-20). `--list-tests` proves discovery, not
execution.

Use the selected application's help for extension options. The SDK `Default`
profile includes `TrxReport` and `CodeCoverage` (see
[native-stack.md](native-stack.md) for opting into extra extensions); an unrecognized option
requires checking the actual registered profile/packages. Pass MTP options
directly, without VSTest `--logger` or `--collect` recipes. Collect reports only
when requested and confirm the resulting files exist; with the SDK artifacts layout,
SDK 11 writes them under `<ArtifactsPath>/test/` unless a results directory or layout
is passed. Before reporting coverage percentages, check that the report contains
the intended production assemblies and classes; an empty report is not coverage evidence.

Let the first changed-code run build and restore normally. Reuse `--no-build`
only with matching binaries, assets, configuration and target framework;
it also skips restore. `--no-restore` requires current restore state.

Read the process result and test counts. Zero tests or all-skipped tests do not
establish a passing requested behavior; on SDK 11 one empty module no longer fails
a multi-module run, so read each module's count. Diagnose the selected project, filter,
framework and [solution/CI inclusion](test-projects.md)
before changing test code. Before `--`, `--minimum-expected-tests` sets a whole-run
minimum that counts skipped tests; after `--` it applies per module and excludes
them. Either fails with exit code 9. Do not invent a count or suppress
zero-test failures. Report the actual command, executed/passed/failed/skipped
counts and requested artifact paths. Correcting a test is
[test implementation](workflow-writing-tests.md), and a published AOT run is
[native verification](workflow-native-aot.md).

## A test that hangs

Set `<EnableMicrosoftTestingExtensionsHangDump>true</EnableMicrosoftTestingExtensionsHangDump>` in the test project
and run it with a limit above its slowest honest test. The run then names the tests that were still running, writes a
dump and ends with exit code 7; the 137 it prints is the code of the test process it killed. Read the dump on the operating system that wrote it:

```sh
dotnet test --project Tests.csproj --hangdump --hangdump-timeout 2m --hangdump-type Heap --results-directory out
dotnet tool exec dotnet-dump -y -- analyze out/<name>_hang.dmp -c threadpool -c parallelstacks -c exit
```

| `threadpool` and the stacks show | Cause | Fix |
| --- | --- | --- |
| One thread under `Task.InternalWaitCore`, idle workers | `.Result` or `.Wait()` where a `SynchronizationContext` has to run the continuation, or on a task nobody completes | `await` |
| Many workers under `Task.InternalWaitCore`, `Workers Idle: 0`, no CPU | Thread pool starvation: each worker waits for work that needs a worker | `await` in the queued work; more threads or a longer timeout only hide it |
| Threads in `Monitor.Enter` | A lock cycle; `syncblk` names the owners | One order for the locks |

`dumpasync` lists what each pending async method waits for. On .NET 11 it warns that it misses methods compiled with
runtime async, so an empty list there proves nothing. For memory that grows over a run, `dumpheap -stat` shows the
types (the largest last) and `gcroot <address>` who holds one; `Byte[]` and `String` are the content, so ask for the
type of yours with a similar count, and compare two dumps before calling it a leak. A count equal to that of
`EventHandler` or `TimerQueueTimer` points at a subscription or timer nobody ended. A dump holds the process's memory,
secrets included: keep it out of artifacts and delete it afterwards.

Run on macOS arm64 with MSTest 4.5.3 and .NET 11 on 2026-12-23, except the lock cycle; the method follows
[meziantou.net's series on dumps](https://www.meziantou.net/diagnosing-thread-pool-starvation-from-a-dotnet-dump-with-an-ai-agent.htm)
(2026-11-18 to 2026-11-21).

Sources: [native MTP CLI](https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-test-mtp)
and [MSTest filters](https://learn.microsoft.com/en-us/dotnet/core/testing/selective-unit-tests?pivots=mstest),
plus the selected application's version-specific help.
