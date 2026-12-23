# Verify native test execution

The [opinionated native stack](native-stack.md)
is MSTest.Sdk 4.5.3 / MTP 2.5.3 with the SDK `Default` extension profile.

Establish the consumer's actual SDK, target framework, runtime identifier,
MSTest packages and runner. The checked baseline is MSTest 4.5.3 with MTP 2.5.3;
these are different versioned components. Preserve the consumer's pins unless
migration is requested. [Version resolution](version-resolution.md)
provides the package and MSBuild evidence.

Separate three extension layers before adding build or host complexity:

1. MSTest framework extensions (attributes, `ITestDataSource`, `Assert.That`
   extensions, fixtures, `ITestFilter`) consumed by the MSTest adapter — custom
   assertions need no MTP plugin, and runtime data providers need no Roslyn
   source generator.
2. MTP host extensions (reporting, host services, CLI options, experimental
   orchestration middleware) registered on the platform builder — optional MTP
   hosting, configuration, and orchestration packages have independent versions
   and (where marked, such as hosting bootstrap and orchestration middleware)
   `TPEXP` status; orchestration middleware composes around one invocation
   rather than acting as a multi-run retry/sharding coordinator.
3. Compile-time discovery generation (`EnableMSTestSourceGeneration`), opt-in
   for ordinary projects and enabled for Native AOT in the checked 4.5.3 SDK
   (recheck defaults when the SDK version changes).

Keep four execution claims separate: generated discovery, generated direct
invocation, managed reflection fallback, and execution of a published Native AOT
binary. Enabling `EnableMSTestSourceGeneration` and passing a managed JIT run
proves neither direct generated invocation nor Native AOT compatibility.
ReadyToRun retains a CLR execution model and is not Native AOT.

Inspect generated sources and relevant `AOTSG`, trimming and AOT diagnostics.
Prefer supported framework attributes and generated invocation over scanning
assemblies or invoking private members; preserve generator warnings unless a
limitation is understood and explicitly scoped. Public provider metadata
parameters (`MethodInfo`/`ParameterInfo`) are not themselves a reflection
workaround. Use evaluated MSBuild properties such as `TargetPath` for build
identity rather than reflecting assembly configuration.

## Commands

```sh
dotnet publish Tests.csproj -c Release -r osx-arm64 -p:PublishAot=true -p:EmitCompilerGeneratedFiles=true -o out
grep -E 'AOTSG|IL[23][0-9]{3}|MSTEST00(02|69|72|88)' publish.log   # publish output, saved before
out/Tests --list-tests                                # names; `--list-tests json` adds the uid for --filter-uid
out/Tests --minimum-expected-tests 14                 # 9: fewer than 14 ran, also when none did; 8 comes only without this option
rg --no-ignore -n ' Name = "|AreAttributesComplete|DynamicDataSources =' obj/Release/net11.0/osx-arm64/generated -g '*Registry.g.cs'
```

Compare the count of `--list-tests` with the managed run's: that finds tests the
generator left out. On macOS the link step needs the Xcode command line tools
(`xcode-select -p`). `PublishAot` in the project file also turns on source generation
in its `ReflectionFree` mode and reports trim and AOT warnings at every build. With
`UseArtifactsOutput`, ask for the paths: `dotnet build -getProperty:IntermediateOutputPath`.
Without `MSTest.Sdk`, `EnableMSTestSourceGeneration` does nothing; reference
`MSTest.SourceGeneration`.

## What the generator reaches

Published and run on 2026-12-22 (MSTest 4.5.3, SDK 11.0.101, osx-arm64):

| Shape | Generated code | In the AOT run |
| --- | --- | --- |
| `[DataRow]` with either name | attribute built in, `AreAttributesComplete = true` | passes |
| `[DynamicData]` from a `public` static property, field or parameterless method, or an `internal` one of the same assembly | direct accessor | passes |
| `[DynamicData]` from a `private` source; by the generator's source also an `internal` one of another assembly, `InternalsVisibleTo` or not | `DynamicDataSources = Array.Empty<…>()`: reflection | passed here, not guaranteed |
| `file` or `private` data attribute | `AreAttributesComplete = false`: reflection | passed here, not guaranteed |
| `file` or `private` test class | skipped, `AOTSG0003` as a warning | **missing, exit code 0** |
| `static` test class, for example one with only assembly fixtures | skipped, `AOTSG0001` as a warning | **its `[AssemblyInitialize]` never runs, exit code 0** |
| generic test class | skipped, `AOTSG0002` as a warning | **missing, exit code 0** |
| class that only inherits `[TestClass]` | skipped, `MSTEST0069` as a warning | **missing, exit code 0** |
| generic test method | `AOTSG0004` as a warning | fails, "missing native code"; passes in a managed run |
| `ref`, `in` or `out` parameter | `AOTSG0005` as a warning | **discovery stops the whole run, exit code 134**, in a managed run too |

Make these errors: `<WarningsAsErrors>$(WarningsAsErrors);AOTSG0001;AOTSG0002;AOTSG0003;AOTSG0004;AOTSG0005;MSTEST0069</WarningsAsErrors>`.
`MSTEST0016` asks for the `static` that `AOTSG0001` rejects: with source generation keep
the fixture class an instance class and suppress `MSTEST0016` on it.
`IsDescriptorSupported = false` is normal for `[DynamicData]`, async tests, custom
data attributes and derived `[TestMethod]`s.

## Limits

Async tests, inheritance, custom execution attributes, dynamic data, generic
tests, inaccessible types, assembly fixture providers, reflection-dependent
plugins, and optional hosting can take fallback paths or hit AOT restrictions
and need evidence for their specific shape. A passing plain test does not
establish support for a different extension. Do not suppress diagnostics
globally, replace real tests with easier shapes, or claim automatic fixture
discovery survived when it did not. In the checked 4.5.1–4.5.3 family,
experimental `AddMSTestTestClassInjection` uses reflection and excludes
source-generated/AOT test execution (`MSTEST0088`), and
`[AssemblyFixtureProvider]` is ignored under AOT (`MSTEST0072`); declare
`[AssemblyInitialize]`/`[AssemblyCleanup]` directly in the consuming assembly
for AOT. A managed hosted suite can still exercise a separately published Native
AOT application; keep those artifact claims distinct. See
[hosting limits](lifecycle.md#hosting-integration-when-available) and
[version notes](version-notes.md).

Publish for the intended RID and execute that published binary through its
supported entrypoint. Inspect case identities, outcomes and required negative
behavior; a compiler error or startup crash is not an expected assertion failure.
Record artifact identity, runtime mode and relevant dependency versions.
[The packaged verifier](executable-evidence.md)
already checks defined managed/AOT shapes (including direct generated invocation
vs reflection fallback); reuse its unchanged evidence rather than publishing
unrelated consumers. Keep reusable extension libraries separate from test
executables and verify registration/discovery with an actual consuming test
project.

Application instrumentation is a separate compatibility boundary. SDK
`AddInstrumentation` is a provider registration API, not a CLR profiler.
Classic CLR profiler injection is not available to a Native AOT application;
source or SDK instrumentation still needs an artifact-level check. Modern unsafe
accessors do not stabilize private runtime payload shapes. Report the verified
shape and unresolved dependencies precisely.
