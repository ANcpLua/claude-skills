# Resolve versions before reusing API guidance

The consumer's resolved packages control implementation. Reference snippets are
known patterns, not a substitute for checking the current API. An unfamiliar
release does not require an entry in this skill before it can be used.

## Get current evidence

Inspect package/SDK pins, central versions, imports, `global.json`, and the
normal runner command. Evaluate the configuration, target framework and RID
used by the task. Never select the newest directory in a global package cache
as evidence for a consumer.

The bundled inspector evaluates MSBuild and reads resolved NuGet assets:

```sh
python3 <skill-directory>/scripts/inspect_mstest.py --project <consumer.csproj>
```

It records the SDK, framework, adapter, MTP/extensions, package source commits,
selected DLL/XML paths, and a fingerprint. Pass repeated `--property NAME=VALUE`
options for configuration/target/RID. An evaluated `RuntimeIdentifier` selects
only the matching framework/RID graph and requires a restore when it is missing.
Without a selected RID, the report includes each restored graph for the framework.
Use `--restore` for implementation when a
restore is appropriate; it refreshes assets using existing package requests.
For read-only reviews, retain the default and report missing/stale resolution.
MSBuild evaluation can download the selected SDK on first use.

Exit 2 means missing evidence or mismatched evaluated/restore inputs. Unchanged
direct requests alone do not prove fresh transitive/floating resolution; restore
when that matters. Inspect each affected consumer, not just one project in a
solution. An absent global runner setting is not proof of VSTest; inspect the
SDK, `DOTNET_TEST_RUNNER` (SDK 11) and actual entrypoint too.

Save the JSON outside the installed skill to cache evidence. `--previous` takes
that report. `requires_api_refresh` is true on first use, a changed fingerprint,
or stale inputs. False permits reuse of checked API evidence for that resolved
configuration; it does not prove compatibility or cover changed application code.
The helper does not upgrade pins or rewrite reference prose.

If evaluation is unavailable, inspect evaluated settings/assets directly and
state the missing evidence. Do not silently use the last known version.

## Refresh the relevant contract

Follow the package's `.nuspec` repository commit or a verified release tag.
Read shipped and unshipped public API files for the relevant assembly and target,
then the implementation when behavior matters. Check signature changes and
experimental annotations; hosted current docs may describe a later release.
Include obsolete annotations in that check; an API listing's member name alone
does not establish that the member is usable. Store downloaded source outside
the consumer's compile globs or as non-source text. The inspector uses MSBuild
and NuGet assets; runtime reflection is not needed to infer the build configuration.

Treat a user-supplied delta as a change index. Check its base/head and package
pins: a branch named for 4.5.1 can contain API notes while its projects still run
4.4.1. Compile against the resolved package to establish the actual contract.
Additive APIs do not establish unchanged runtime behavior.

For later releases, resolve the requested capability directly. Do not carry an
old restriction forward as a permanent prohibition or treat an introduction
version as a guarantee for every future release. Prefer a newly available
built-in capability when it meets the task. Preserve consumer versions unless
an upgrade was requested.

## Check declared APIs and experimental/obsolete markers

When a type or member's availability or signature is uncertain, inspect the
consumer's resolved package with RefTrace (`dotnet tool install --global RefTrace`,
0.14.0 or later):

```sh
ref api MSTest.TestFramework 4.5.3 --type 'Microsoft.VisualStudio.TestTools.UnitTesting.Assert'
ref api MSTest.TestFramework 4.5.3 --since 4.3.0
```

`ref api` covers both package assemblies (on .NET 8 and 9, `MSTest.TestFramework`
delivers `MSTest.TestFramework.Extensions.dll` through build targets);
`MSTest.Extensions.Hosting` and `Microsoft.Testing.Platform` are separate
packages. Kept API notes live in
[ANcpLua/dotnet-api-notes](https://github.com/ANcpLua/dotnet-api-notes).

- Experimental and obsolete members carry `[experimental MSTESTEXP]` or
  `[obsolete: <message>]` in `ref api` output, and members inherit their
  containing type's status. MSTest 4.5.3 marks 11 types experimental (including
  retry, test-filter, and planned-test types) and marks `Assert.Equals` obsolete
  as an error (checked 2026-11-30; declared API unchanged from 4.5.1 to 4.5.3).
- Acknowledge `MSTESTEXP` (or `TPEXP` for handwritten experimental MTP calls)
  locally on the specific member or call site rather than suppressing it
  project-wide, except where `TPEXP` is emitted by SDK-generated bootstrap code
  (such as `MicrosoftTestingPlatformEntryPoint` for optional hosting), where
  `<NoWarn>$(NoWarn);TPEXP</NoWarn>` is scoped to that project
  ([executable evidence](executable-evidence.md)).
- Distinguish declared signatures from runtime, serialization, or Native AOT
  behavior; source `main` is research material rather than proof of a consumer's
  pinned package contract.

Report versions, target/runner, source revision and focused checks. When updating
the skill itself, replace stale wording in the relevant reference; record dated
evidence in [version notes](version-notes.md). Repository verification accepts
exact SDK versions and tests isolated copies, preserving consumer pins.
