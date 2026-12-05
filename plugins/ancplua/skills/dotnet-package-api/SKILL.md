---
name: dotnet-package-api
description: "Use when a build fails because a type or member that documentation, an example or your memory names does not exist in a NuGet package (CS0117, CS1061, CS0246, CS1501), when raising a package version and asking what changed, when Microsoft Learn, a README, the NuGet page and the package disagree about an API, or when asked what API a package version has. Not for routine code against a package whose API you have no reason to doubt. Takes the newest stable version listed on nuget.org as the source of truth, not GitHub releases, documentation or training data. Reads the public API from the package with RefTrace (`ref api PackageId`), lists what changed between two versions (`--since`), and reads the kept notes in ANcpLua/dotnet-api-notes (sourceapi.md, CHANGES.md, microsoftlearnmcpdocumentation.md) for followed packages. Analyzer and source-generator projects pin Microsoft.CodeAnalysis to the compiler inside their SDK instead. For C# language features use csharp-15; for MSTest assertions use mstest-assertions."
---

# The API a .NET package really has

Documentation lags packages, and so does training data. When there is a reason to doubt an API, take it
from the package itself. Routine code against a package you know needs none of this.

Observed on 2026-11-29 for System.CommandLine: 3.0.0 was the newest stable version on nuget.org,
published 2026-11-10. The ten Microsoft Learn pages for it were last updated between 181 and 465 days
earlier, and the overview page names no package version. The newest entry in the GitHub release list of
`dotnet/roslyn` was from June 2022. Three rules follow:

- **The version** is the one the project resolves. When you choose one, it is the newest stable
  version listed on nuget.org. A GitHub "latest release" can be years old, and a prerelease has a
  different API than the stable version next to it.
- **The API** is what the package's assemblies declare. Read it; don't recall it.
- **Documentation** shows usage and intent. Check every name it uses against the API before you
  write it down.

## 1. Read the API

RefTrace is a .NET tool (`dotnet tool install --global RefTrace`, version 0.14.0 or later, .NET 11
runtime). In a repository with a tool manifest that pins it, call `dotnet tool run ref` instead of `ref`.

```sh
ref api System.CommandLine                                  # newest listed stable version
ref api System.CommandLine 3.0.0 --type 'System.CommandLine.Option*'
ref api System.CommandLine 3.0.0 --since 2.0.15             # what changed between two versions
```

The output is Markdown with one declaration per line. Names are metadata names: `+` joins nested
types, and a backtick with a number marks a generic type, as in ``Option`1<T>``. The header names the
version, its publish date, the framework folder that was read and the package's SHA-256. `--json`
gives the same data as a report. Exit code 2 means RefTrace reached no answer; fix the input it names.

- Read the version the project resolves, not the newest one, when they differ:
  `ref packages --package '<PackageId>'` shows the resolved version of a restored project.
- `--framework netstandard2.0` reads another framework folder of the package. The default is the newest
  .NET folder, which can declare more than the folder an older target framework gets.
- A `.nupkg` file works in place of the package ID, for a package that isn't on nuget.org.
- `[experimental <diagnostic ID>]` or `[obsolete: <message>]` in front of a declaration means the
  compiler reports that diagnostic where the API is used; a member also carries what its type says.
  Don't build on an experimental API without saying so, and use the replacement an obsolete message names.
- The listing includes an assembly the package brings in through its build files instead of `lib/`,
  and names the build file. A condition in that file can select another copy for a project; when that
  matters, check the assemblies the project's build really references.
- The listing is the declared public and protected API. It says nothing about behavior.

## 2. Use the kept notes for followed packages

[ANcpLua/dotnet-api-notes](https://github.com/ANcpLua/dotnet-api-notes) keeps this output per package
and updates it by pull request when a new version appears. `watch.json` lists the followed packages.
For a package `<PackageId>` the files are under
`https://raw.githubusercontent.com/ANcpLua/dotnet-api-notes/main/packages/<PackageId>/`:

- `sourceapi.md`: the API of the newest listed stable version.
- `CHANGES.md`: one section per version, newest first, with the publish date. Read the sections
  published after your training cutoff to learn what you don't know yet.
- `microsoftlearnmcpdocumentation.md`: the Microsoft Learn pages for the package, how old each is
  relative to the version, and the names in its code samples that the package no longer has.

When a package you keep meeting isn't followed, add it to `watch.json` there, commit to `main` and
push; the repository's README says how.

## 3. When documentation and the package disagree

1. Name the version each source describes. A Learn page shows its "last updated" date, not a package
   version; compare that date with the version's publish date.
2. The package wins. Write the code against the declarations from step 1.
3. Say which source was stale, with its date, so Alexander can judge the other pages from it.
4. Don't fall back on what you remember of an older API. If the declaration you need isn't there,
   look for its replacement in `CHANGES.md` or with `--since`.

## Analyzers and source generators

A Roslyn analyzer or generator loads into the compiler of the SDK that builds the consuming project.
Pin `Microsoft.CodeAnalysis.*` to that compiler's version, not to the newest one on nuget.org: with SDK
11.0.100 that is 5.12.0, and a newer reference fails to load there (CS9057; observed 2026-11 in
ANcpLua/ancplua-fprog). Read that version's API: `ref api Microsoft.CodeAnalysis.CSharp 5.12.0`.

A fix can exist only in a prerelease. `ref api <PackageId> --prerelease` reads the newest listed one,
and `--source <service index URL>` reads a feed other than nuget.org. Use the feed the project's
`nuget.config` already names; adding a feed is the project owner's decision.

## Without a shell

In a chat without tools to run commands, read the notes files from the URLs in section 2. For a package
that isn't followed, say that you could not read the package, compare the NuGet page's version and date
with the documentation's date, and mark every API name you give as unverified.
