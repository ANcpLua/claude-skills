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
