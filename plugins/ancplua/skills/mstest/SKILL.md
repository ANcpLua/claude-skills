---
name: mstest
description: "Use when writing, running, reviewing or troubleshooting MSTest tests on Microsoft.Testing.Platform (MSTest.Sdk 4.5.3 / MTP 2.5.3): creating or fixing a test project, `dotnet test` selection, `--filter`, `--treenode-filter`, `--filter-uid`, TRX/coverage, zero tests discovered, `testconfig.json`, lifecycle and fixtures (AssemblyInitialize, ClassInitialize, TestInitialize, cleanup order), `[DataRow]`/`[DynamicData]`/`ITestDataSource`, parallelism, retries and timeouts, custom test attributes, test-quality/gap/smell reviews, source-generated or Native AOT tests, and diagnostics like `MSTEST0049`, `MSTEST0069`, `MSTEST0074`-`MSTEST0076`, `MSTEST0088`, `MSTESTEXP`, `TPEXP` and `AOTSG` generator warnings. Works from the consumer's resolved MSTest and MTP versions. For choosing or replacing a built-in assertion use mstest-assertions; for a package's API by version use dotnet-package-api."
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

## Select the requested workflow

1. Identify the requested outcome and its boundary. Read the consumer's project
   instructions, SDK/package pins and test entrypoint when implementation or
   execution is requested. Use [version resolution](references/version-resolution.md)
   and [the inspector](scripts/inspect_mstest.py) when its API evidence is unclear.
2. Read the matching workflow or topic reference below and only what the task
   needs. A command-only answer does not authorize execution; a review does not
   authorize edits, mutation trials or a suite-wide audit.
3. For changes, verify the observable outcome through the normal repository
   entrypoint. Preserve required failures, cleanup and data-row identity.
   Report static findings, executed results and unresolved limits separately.

| Requested task | Read |
| --- | --- |
| Version/SDK pins, declared APIs, `MSTESTEXP` / `TPEXP` or obsolete checks | [Version & API resolution](references/version-resolution.md) |
| Write or fix tests, boundaries, scopes, or project/solution/CI inclusion | [Test implementation](references/workflow-writing-tests.md), [Project discovery](references/test-projects.md) |
| Run or discover tests, `--filter` / `--treenode-filter` / `--filter-uid`, TRX/coverage, zero tests | [Native MTP execution](references/workflow-run-tests.md) |
| `[DataRow]`, `[DynamicData]`, `ITestDataSource`, `TestDataRow<T>`, `ArgumentsDisplayName` | [Data providers](references/data.md) |
| Lifecycle hooks, `TestContext`, `[ResourceLock]`, parallel state, optional hosting | [Lifecycle and cleanup](references/lifecycle.md) |
| Custom `TestMethodAttribute`/`TestClassAttribute`, `TestContext.Current`, conditions, retries, `ITestFilter` | [Execution policies](references/execution.md), [Extension design](references/workflow-extensions.md) |
| Practical correctness, oracle/evidence rubric, ownership, flakiness or maintainability review | [Test review](references/workflow-test-review.md) |
| Focused report on assertion strength and accepted wrong results | [Assertion review](references/workflow-assertion-review.md) |
| Explicitly requested formal test-smell taxonomy | [Test smells](references/workflow-test-smells.md) |
| Outcomes the current suite would miss | [Test gaps](references/workflow-test-gaps.md) |
| Evidence for an identified change and revision | [Change evidence](references/workflow-test-value.md) |
| `EnableMSTestSourceGeneration`, `AOTSG`, MTP host layers, trimming or published Native AOT tests | [Native verification](references/workflow-native-aot.md) |

## Evidence and API boundaries

Read a signature from the package itself, not from memory: `ref api MSTest.TestFramework <version>
--type '<type glob>'` lists the declared API of the resolved version, and `--since <older version>`
lists what changed ([version resolution](references/version-resolution.md)). [Modern examples](references/modern-apis.md),
[anti-patterns](references/antipatterns.md), [failure prevention](references/failure-prevention.md),
[version notes](references/version-notes.md), and [source routes](references/sources.md) provide dated
behavior, analyzer diagnostics, and upstream references. Installed packages and matching sources control
consumer-specific claims.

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
