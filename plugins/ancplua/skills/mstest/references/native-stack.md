# Opinionated native MSTest stack

Use this stack for new tests and extension examples unless another
configuration is explicitly selected:

| Component | Choice |
| --- | --- |
| MSBuild project SDK | `MSTest.Sdk` 4.5.3 |
| Framework and adapter | SDK-managed MSTest 4.5.3 |
| Runner | Native `Microsoft.Testing.Platform` 2.5.3 |
| Extension profile | SDK `Default` (`TrxReport` and `CodeCoverage`; omit `TestingExtensionsProfile`) |
| Coverage | SDK-managed `Microsoft.Testing.Extensions.CodeCoverage`, enabled when requested |
| C# version | Target-framework default; omit a speculative `latest` override |

MTP 2.5.3 is the platform version, not the MSTest.Sdk package version. Native MTP
means the supported platform runner; it does not mean every test runs as Native
AOT. AOT requires separate publication and execution evidence.

The root configuration is (`net10.0` with SDK 10.0.4xx works the same way):

```json
{
  "sdk": { "version": "11.0.101", "rollForward": "latestPatch" },
  "msbuild-sdks": { "MSTest.Sdk": "4.5.3" },
  "test": { "runner": "Microsoft.Testing.Platform" }
}
```

```xml
<Project Sdk="MSTest.Sdk">
  <PropertyGroup>
    <TargetFramework>net11.0</TargetFramework>
    <MSTestAnalysisMode>Recommended</MSTestAnalysisMode>
  </PropertyGroup>
</Project>
```

Let the SDK import the framework, adapter, native runner entrypoint and default
profile extensions. Do not add another bootstrap, VSTest bridge, duplicate
references or manual registration for an extension the SDK already supplies. A
custom MTP host extension is warranted only for actual host behavior. Leaving
`TestingExtensionsProfile` unset selects `Default` (`TrxReport` and
`CodeCoverage`, checked against `MSTest.Sdk` 4.5.3 on 2026-12-17); runtime use
of reporting or coverage still requires its CLI option. Setting `AllMicrosoft`
pulls in 8 additional extensions (`Fakes`, `AzureDevOpsReport`,
`GitHubActionsReport`, `HtmlReport`, `HotReload`, `Retry`, `CrashDump`,
`HangDump`), including Windows-only `Microsoft.QualityTools.Testing.Fakes` and
`.NET 8` `System.Windows.Extensions` / `System.Security.Permissions` packages
(12+ extra transitive packages per test project, measured 2026-12-17): opt into
individual `EnableMicrosoftTestingExtensions*` properties — or `AllMicrosoft`
when explicitly requested — instead of enabling it by default. Neither
`Default` nor `AllMicrosoft` opts into experimental or API-only features. Do
not add a VSTest coverage collector (such as `Microsoft.CodeCoverage`) or
duplicate profile-owned references alongside `Microsoft.Testing.Extensions.CodeCoverage`.

Use constructor/property `TestContext` injection in ordinary tests and the native
experimental `TestContext.Current` in an executor that needs invocation context.
MSTest establishes and flows that context; do not copy its cancellation token
into another AsyncLocal, create a substitute ambient context, add a
`CancellationToken.None` fallback or a compatibility `#if`. Scope the experimental
dependency to the member that uses it. A custom scope marker used to prove a
decorator is executing is distinct from reimplementing the invocation context.

The SDK runs native fixture/lifecycle hooks. A custom attribute still implements
its own policy and composes with the supplied original executor once; the SDK
cannot infer that policy. Preserve result arrays and row identities. Independent
cases use native rows with named shared contract constants and typed enum
selectors. A literal whose exact spelling is being tested needs an independent
oracle; using one constant on both sides must not conceal a wire-contract change.

For an existing repository, inspect its actual resolved configuration before
making claims. Report a mismatch with this stack; change existing pins or runner
settings when migration is requested. Reviews remain read-only. Version
inspection exists to detect drift and resolve APIs, not to maintain legacy
fallback implementations in examples.

Sources: [MSTest SDK configuration](https://learn.microsoft.com/en-us/dotnet/core/testing/unit-testing-mstest-sdk),
[native execution](workflow-run-tests.md), and
[native verification](workflow-native-aot.md). Use the
[lifecycle](lifecycle.md) reference for resource ownership and cleanup.
