# Write native MSTest tests

The [opinionated native stack](native-stack.md)
is MSTest.Sdk 4.5.3 / MTP 2.5.3 with the SDK `Default` extension profile.

Use MSTest 4.5.3 / Microsoft.Testing.Platform 2.5.3 as the checked baseline.
For an existing consumer, its resolved packages and normal runner determine the
available APIs. [Version resolution](version-resolution.md)
provides lookup when those inputs differ; conceptual questions need no restore.

Identify whether the behavior is pure logic (unit), interacting components
(integration), an assembled application (end-to-end), a packed package consumer,
or a shared test-helper library. Project names such as `*.Tests` are hints rather
than proof of scope or framework version; inspect each affected project's SDK,
references, and actual cases, and resolve per-project pins through
[version resolution](version-resolution.md). Candidate-package tests must pack
first and restore from that package source rather than falling back to a project
reference or cached public release. Unit-generation advice to isolate external
dependencies applies to units; integration and end-to-end cases retain the real
boundary they verify. Before adding a new case/project, establish its normal
repository discovery and CI entrypoint; a standalone green run does not prove
that entrypoint finds it. For project creation or missing solution/CI inclusion,
read [project discovery](test-projects.md).

For API availability or version/configuration differences, use
[version resolution](version-resolution.md) or
[modern examples](modern-apis.md). For a targeted assertion correction, use
[resolved assertion APIs](assertions.md). Load those details only when the
current implementation needs them. Execution-only requests belong to
[native execution](workflow-run-tests.md).

Use `[TestMethod]` with native `[DataRow]` for independently selectable constant
cases; typed `[DynamicData]` fits computed data. Framework expansion preserves
row identity and lifecycle. Immutable descriptions can be shared; mutable state
belongs to each invocation. Enum selectors stay typed; shared contract strings
use published or owned constants. No scenario needs a name copied from another
repository.

Prefer the resolved version's specific `Assert` operation, expected/actual order
and typed result over generic Boolean checks or hard casts. The oracle describes
the intended behavior independently of its implementation. Required parents,
results and events are asserted before their properties; conditional checks can
otherwise hide missing evidence. Async assertions and operations are awaited.

Match lifecycle signatures to the work: synchronous construction/setup and
`IDisposable` remain appropriate for synchronous resources; use native async
initialization and `IAsyncDisposable` for awaited acquisition and teardown.
These styles can coexist. Base/derived setup is a framework lifecycle contract
([lifecycle](lifecycle.md)); avoid manually calling base hooks, invoking test
methods via `MethodInfo.Invoke`, or reflecting over assembly configuration when
MSBuild properties (`Configuration`, `TargetPath`, RID) already supply build
metadata. Native `TestContext` supplies cancellation. Shared startup has fixture
ownership while individual tests can cancel their waits. Cleanup releases and
joins original work before disposal, including after failed assertions.
Sequential dependencies remain sequential even in async code; concurrency
applies to independent work.

Use the focused test entrypoint for compilation and execution, retaining native
failures and diagnostics. A child runner fits native failure/inconclusive
reporting, discovery checks, or required process isolation rather than ordinary
unit assertions; prefer built-in SDK reporting extensions before building a
custom reporter or `IDataConsumer`. [Assertion API resolution](assertions.md),
[data](data.md) and [lifecycle](lifecycle.md) contain the relevant API details.
Read lifecycle's process-global state guidance before changing environment
variables, console streams or parallel resource locks; analyzer silence alone
does not establish isolation. Keep downloaded framework research `.cs` files
outside SDK project compile globs so they are not compiled as part of the suite.
For conversion, capture or privacy changes, use the relevant
[failure-prevention lesson](failure-prevention.md)
to choose a distinguishing case rather than copying an entire scenario suite.
