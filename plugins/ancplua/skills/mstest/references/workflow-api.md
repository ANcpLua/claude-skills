# Resolve MSTest API questions

Start with the requested symbol or behavior. For a consumer project, resolve its
MSTest package and target asset before applying version-specific guidance. The
checked baseline here is 4.5.3; a question alone needs no restore or project edits.
Use [version resolution](version-resolution.md)
when the installed version or assembly differs from that baseline.

1. When a type's or member's availability or signature is uncertain, read it from the
   package with RefTrace (`dotnet tool install --global RefTrace`, 0.14.0 or later):

   ```sh
   ref api MSTest.TestFramework 4.5.3 --type 'Microsoft.VisualStudio.TestTools.UnitTesting.Assert'
   ref api MSTest.TestFramework 4.5.3 --since 4.3.0     # what a newer version added, removed or changed
   ```

   Use the version the consumer resolves. The listing covers both assemblies of the
   package: on .NET 8 and 9 the package hands `MSTest.TestFramework.Extensions.dll` to the
   consumer through its build targets, and the listing names the build file it came from.
   `MSTest.Extensions.Hosting` and `Microsoft.Testing.Platform` are packages of their own. The kept notes for followed packages are in
   [ANcpLua/dotnet-api-notes](https://github.com/ANcpLua/dotnet-api-notes).
2. For combinatorial data, dependencies, resource locks, conditions, hosting or
   configuration, read the relevant section of
   [modern-apis.md](modern-apis.md). These are version-checked examples.
3. Distinguish a declaration from runtime behavior. Use the matching source or
   packaged probe when an answer depends on execution, serialization or AOT.
4. Explain the resolved API and its limits. Run a focused probe only when the
   requested answer needs evidence not already available.

## Boundaries and gotchas

- An experimental or obsolete type or member has `[experimental MSTESTEXP]` or
  `[obsolete: <message>]` in front of its declaration, and a member also carries what its
  type says. MSTest 4.5.3 marks 11 types experimental, among them the retry, test-filter
  and planned-test types, and `Assert.Equals` is obsolete as an error (checked 2026-11-30).
  Using an experimental API needs a local `MSTESTEXP` acknowledgment at that use.
  Between 4.5.1 and 4.5.3 the declared API of `MSTest.TestFramework` did not change.
- Source `main` is research material, not proof of the consumer's package contract.
- Experimental acknowledgments belong to the affected API use, not a blanket
  project suppression. Use the diagnostic emitted by the actual package.
- Host-injected tests and a NativeAOT test host have different compatibility
  limits. A managed test can still launch a NativeAOT application under test.
- An API lookup does not authorize rewriting tests or creating a custom runner.

For implementation use [test implementation](workflow-writing-tests.md).
For a precise assertion choice or replacement use
[resolved assertion APIs](assertions.md); for a report-only strength
assessment use [assertion review](workflow-assertion-review.md).
Do not load all three for an ordinary API question.
