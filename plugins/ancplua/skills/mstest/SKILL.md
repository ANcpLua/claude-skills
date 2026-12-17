---
name: mstest
description: "Use when writing, running, reviewing or troubleshooting MSTest tests on Microsoft.Testing.Platform: creating or fixing a test project, `dotnet test` or `dotnet run` selection, filters, TRX and coverage, zero tests discovered, lifecycle and fixtures (AssemblyInitialize, ClassInitialize, TestInitialize, cleanup order), data rows and DynamicData, parallelism, retries and timeouts, custom test attributes and reusable extensions, test-quality, gap and smell reviews, and source-generated or Native AOT test execution. Works from the consumer's resolved MSTest and MTP versions (checked against MSTest 4.5.3 and MTP 2.5.3). For choosing or replacing a built-in assertion use mstest-assertions; for a package's API by version use dotnet-package-api."
---

# Native MSTest testing

Handle the requested testing task using the consumer's resolved MSTest and
Microsoft.Testing.Platform APIs. This skill owns its references, inspection
script and executable fixtures; they work without another skill.

The checked [native stack](references/native-stack.md) is MSTest.Sdk/MSTest
4.5.3, MTP 2.5.3 and the SDK `Default` extension profile (`TrxReport` and
Microsoft.CodeCoverage). Preserve the
consumer's pins and runner unless a migration is requested. A conceptual
question needs no project creation or restore; a review stays read-only.

## Select the requested workflow

1. Identify the requested outcome and its boundary. Read the consumer's project
   instructions, SDK/package pins and test entrypoint when implementation or
   execution is requested. Use [version resolution](references/version-resolution.md)
   and [the inspector](scripts/inspect_mstest.py) when its API evidence is unclear.
2. Read the matching workflow below and only the topic references it needs.
   A command-only answer does not authorize execution; a review does not authorize
   edits, mutation trials or a suite-wide audit.
3. For changes, verify the observable outcome through the normal repository
   entrypoint. Preserve required failures, cleanup and data-row identity.
   Report static findings, executed results and unresolved limits separately.

| Requested task | Read |
| --- | --- |
| API signature, availability, release difference or configuration | [API lookup](references/workflow-api.md) |
| Write or fix tests, create a test project, repair solution/CI inclusion | [Test implementation](references/workflow-writing-tests.md) |
| Run or discover tests, choose filters, collect TRX/coverage, diagnose zero tests | [Native MTP execution](references/workflow-run-tests.md) |
| Reusable data, domain assertions, execution attributes, policies or fixtures | [Extension design](references/workflow-extensions.md) |
| Practical correctness, ownership, flakiness or maintainability review | [Test review](references/workflow-test-review.md) |
| Focused report on assertion strength and accepted wrong results | [Assertion review](references/workflow-assertion-review.md) |
| Explicitly requested formal test-smell taxonomy | [Test smells](references/workflow-test-smells.md) |
| Outcomes the current suite would miss | [Test gaps](references/workflow-test-gaps.md) |
| Evidence for an identified change and revision | [Change evidence](references/workflow-test-value.md) |
| Generated invocation, trimming or published Native AOT tests | [Native verification](references/workflow-native-aot.md) |

## Evidence and API boundaries

Read a signature from the package itself, not from memory: `ref api MSTest.TestFramework <version>
--type '<type glob>'` lists the declared API of the resolved version, and `--since <older version>`
lists what changed ([API lookup](references/workflow-api.md)). [Modern examples](references/modern-apis.md) and
[anti-patterns](references/antipatterns.md) provide dated behavior and analyzer
notes. Installed packages and matching sources control consumer-specific claims.

Built-in assertion API selection must preserve the intended equality, identity,
ordering and exception contract. [Assertion guidance](references/assertions.md)
covers API resolution and reusable domain assertions; the separately installable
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
