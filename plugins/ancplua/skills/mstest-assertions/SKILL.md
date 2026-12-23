---
name: mstest-assertions
description: "Use when writing, reviewing or replacing MSTest assertions on MSTest 4.5 with Microsoft.Testing.Platform (checked against 4.5.3): choosing among AreEqual, AreSame, AreSequenceEqual, HasCount, ContainsSingle, IsInstanceOfType, IsExactInstanceOfType, Throws, ThrowsExactly and AreEquivalent; equality, floating-point tolerance and collection semantics; migrating CollectionAssert, StringAssert or ThrowsException; fixing MSTEST analyzer warnings about asserts; NativeAOT limits of assertions. Keeps the test's intended contract."
---

# MSTest 4.5: the best assertion for the contract

Verified against the published MSTest.TestFramework **4.5.1** (`lib/net9.0`,
consumed from .NET 11), its release sources, and the current TestFX sources,
then rechecked against **4.5.2** and **4.5.3**. MSTest.Sdk 4.5.3 selects
Microsoft.Testing.Platform 2.5.3; both were the newest stable releases on nuget.org
on 2026-11-28. The `Assert` class is the same in 4.5.1, 4.5.2 and 4.5.3; see
[version evidence](references/version-evidence.md).
This skill targets the **4.5 API**. The highest priority is the most specific
assertion that proves the intended contract and produces useful failure evidence.
Improve an inferior assertion directly; leave an already suitable assertion alone.
Do not recommend weaker checks, legacy assertions, or historical fallbacks.
Check the resolved package/asset when compiling; if a different
version is installed, report that mismatch rather than silently downgrading the
recommendation. The `main` branch is research material, not the package contract.
See [version evidence](references/version-evidence.md)
when comparing releases, checking AOT annotations, or updating this skill.

The skill, examples and verifier are self-contained. They do not depend on an
application repository, global skill installation, or other skills in the plugin.
Without a shell (Gemini Web, whose copy also has no `scripts/`), read signatures from the release
sources linked in version evidence, give the person the command that would settle a doubt, and say
that nothing was run.

## Selection priority

Select the dedicated 4.5 assertion for the behavior the test promises. The
contract comes from the requested behavior and public API, not merely from what
the current implementation happens to do. Preserve required aspects without
inventing additional ones. More restrictive is not automatically more correct.
Prefer dedicated assertions over equivalent hand-written Boolean expressions.
Do not add redundant assertions merely to use more methods.

For example, preserving an assignee usually means preserving its value, not its
object identity. Use `AreEqual` for that contract. Use `AreSame` when reusing the
exact instance is itself promised, such as preserving a failure object through
`Map`/`Bind`. Do not turn incidental reference reuse into a new API requirement.

| Required contract | Preferred assertion |
| --- | --- |
| Value equality | `AreEqual(expected, actual)`, with the intended comparer where needed |
| Number within a tolerance | `AreEqual(expected, actual, delta)` for `double`, `float`, `decimal` or `long` |
| Same reference instance | `AreSame(expected, actual)` |
| Null / non-null result | `IsNull` / `IsNotNull`; add state/content checks when those are the contract |
| Assignable to a required type, then access typed members | `var typed = IsInstanceOfType<T>(actual)` |
| Exactly a runtime type, then access typed members | `var typed = IsExactInstanceOfType<T>(actual)`; `IsNotExactInstanceOfType<T>` for the negation |
| Exactly N items | `HasCount(n, collection)` |
| Empty / non-empty | `IsEmpty` / `IsNotEmpty` |
| Exactly one total item / one matching item | `ContainsSingle(collection)` / `ContainsSingle(predicate, collection)`; use the returned item |
| Ordered element equality | `AreSequenceEqual(expected, actual)` |
| Unordered equality including duplicate frequencies | `AreSequenceEqual(expected, actual, SequenceOrder.InAnyOrder)` |
| A sequence that has to differ | `AreNotSequenceEqual(notExpected, actual)`, with `SequenceOrder.InAnyOrder` when a new order alone is no difference |
| Element membership / subset | `Contains` / `DoesNotContain` / `ContainsAll`, only for membership/subset contracts. Both `…All` forms count duplicates: `[1]` does not contain all of `[1, 1]`. `DoesNotContainAll(notExpected, collection)` passes as soon as one of the items is missing or too few; for "none of them" call `DoesNotContain` for each |
| Unique elements / all non-null / all of a type | `AreAllDistinct` / `AreAllNotNull` / `AreAllOfType<T>` |
| String prefix / suffix / substring / regex | `StartsWith` / `EndsWith` / `Contains` / `MatchesRegex`, with intended comparison options |
| Numeric bound, range, sign | Exclusive bounds `IsGreaterThan` / `IsLessThan`; inclusive bounds `IsGreaterThanOrEqualTo` / `IsLessThanOrEqualTo`; `IsInRange`; `IsPositive` / `IsNegative`. Expected bounds first |
| Exception type, allowing derived types | `Throws<T>` / `ThrowsAsync<T>` |
| Exact exception type | `ThrowsExactly<T>` / `ThrowsExactlyAsync<T>`; inspect the returned exception when its properties matter |
| Recursive public-member graph contract | `AreEquivalent`, explicitly choosing strictness and accounting for its equality shortcuts |
| Actual Boolean or overloaded-operator contract | `IsTrue` / `IsFalse` |

## Replacements that lose the contract

Do not recommend `CollectionAssert`, `StringAssert`, or `ThrowsException` as
4.5 alternatives; `ThrowsException` no longer exists (CS0117). Do not replace
content checks with count, a precise type check with a hard cast, or typed
exception assertions with manual try/catch. `IsInstanceOfType<T>` allows derived
types; when the contract requires the exact runtime type, use
`IsExactInstanceOfType<T>`, whose failure names the expected type, rather than
comparing `GetType()` with `typeof(T)`. A genuine presence-only contract is
correctly tested by `IsNull`/`IsNotNull`; do not invent extra requirements.

### Analyzer findings

MSTest.Analyzers ships with MSTest.Sdk. Its `Recommended` mode
(`<MSTestAnalysisMode>Recommended</MSTestAnalysisMode>`) raises these assertion
rules as warnings, which fail a build that treats warnings as errors:

| Rule | Finding | Response |
| --- | --- | --- |
| MSTEST0017 | Expected and actual are swapped | Put the expected value first |
| MSTEST0025 | An assertion always fails | Use `Assert.Fail`. In 4.5.2 and 4.5.3 it also flags `AreEqual("a", "A", ignoreCase: true)`, which passes; give such a test a non-constant argument rather than suppressing the rule |
| MSTEST0037 | `IsTrue`/`IsFalse` wraps a comparison a dedicated assertion covers | Use the dedicated assertion, except where the overloaded operator itself is the contract; then suppress the rule on that line and say why |
| MSTEST0046 | `StringAssert` | The string assertions on `Assert` |
| MSTEST0051 | `Assert.Throws` wraps more than one statement | Arrange outside, keep only the throwing call inside |
| MSTEST0058 | An assertion inside a `catch` block, which never runs when nothing is thrown | `Throws` or `ThrowsExactly`, or their `Async` forms, then assert on the exception they return |
| MSTEST0065 | `AreEqual` on collections | `AreSequenceEqual` with the intended order |
| MSTEST0068 | `CollectionAssert` | The collection assertions on `Assert` |

## Equality and collection semantics

Choose the assertion whose semantics match the test contract. Expected first,
actual second. Preserve the distinction between identity, equality, ordering,
cardinality, multiplicity, and the particular members the test promises to verify.

```csharp
Assert.AreEqual(expected, actual);
Assert.AreSame(expectedInstance, actualInstance);
Assert.HasCount(expectedCount, collection);
Assert.AreSequenceEqual(expectedItems, actualItems);
Assert.AreSequenceEqual(expectedItems, actualItems, SequenceOrder.InAnyOrder);
Assert.IsEmpty(collection);
Assert.IsNotEmpty(collection);
var only = Assert.ContainsSingle(collection);
var matching = Assert.ContainsSingle(item => item.IsPending, collection);
```

- Generic `AreEqual<T>` without an explicit comparer uses
  `EqualityComparer<T>.Default`. It is not an automatic recursive graph comparison.
  Specialized overloads, for example strings and floating-point tolerance, have
  their own contracts; inspect the overload actually selected.
- Floating-point results need the `delta` overload: `AreEqual(0.3, 0.1 * 3)` fails
  with actual `0.30000000000000004`, while `AreEqual(0.3, 0.1 * 3, 1e-9)` passes.
  With a delta, NaN equals NaN and `AreEqual` takes an infinity as equal to the
  same infinity; `AreNotEqual` does not, so with a delta it passes for two equal infinities
  (run on 4.5.3, 2026-12-23). A negative or NaN delta throws `ArgumentOutOfRangeException`, not an assertion
  failure.
- `decimal` and `long` have the `delta` overload too. `AreEqual` refuses a negative
  delta there as well, but `AreNotEqual` does not check it: with a negative one it
  passes for every pair, equal ones included (4.5.1 to 4.5.3).
- A C# union is a wrapper, not an instance of its contained case. To assert the
  payload type, use `Assert.IsInstanceOfType<Failure>(result.Value)` and inspect
  the returned value. Applying that assertion to `result` boxes the wrapper and
  tests the wrong object. A deliberate `result is Failure` pattern also inspects
  the case; do not mechanically rewrite it as a type assertion on the wrapper.
- Generic `AreSequenceEqual<T>` without an explicit comparer uses default element
  equality. Nested arrays/collections do not automatically become deep comparisons.
  `SequenceOrder.InAnyOrder` ignores order but retains duplicate frequencies.
  A supplied `IEqualityComparer<T>` deliberately changes element equality.
  Prefer supported Span/Memory overloads over conversions at the call site;
  this is not a blanket allocation-free guarantee. In 4.5.1 to 4.5.3 the
  graph-comparison Span overloads themselves use `ToArray()` internally.
- `HasCount` proves only count; `IsEmpty`/`IsNotEmpty` prove emptiness/non-emptiness.
  These collection assertions are not a replacement for an explicit null contract:
  on a null collection they throw `ArgumentNullException` instead of failing the
  assertion. When the collection can be null, assert `IsNotNull` first.
- `ContainsSingle(collection)` proves exactly one total item and returns it.
  `ContainsSingle(predicate, collection)` proves exactly one matching item; other
  nonmatching items may exist. Keep the predicate when replacing `Single(predicate)`.
- `ImmutableArray<T>.Equals` and `==` compare the underlying array identity.
  For element equality use `AreSequenceEqual` with the intended order/comparer.
- Do not blindly replace `Assert.IsTrue(a == b)` with `AreEqual(a, b)`: an
  overloaded operator can intentionally differ from `Equals`/`IEquatable<T>`.
  Likewise, preserve overload-specific null semantics and reference identity.
- Replace `CollectionAssert.AreEquivalent` with the supported
  `AreSequenceEqual(..., SequenceOrder.InAnyOrder)` only when that is the same
  intended element/comparer contract. It is not the new `Assert.AreEquivalent`.

## Several failures at once, and reading a failure

- `using (Assert.Scope())` collects the failures inside the block and throws at its end: a
  single failure as it is, several as one `AssertFailedException` around an
  `AggregateException` that holds each of them. It is experimental in 4.5.1 to 4.5.3; acknowledge `MSTESTEXP` where it is used, with
  a `#pragma warning disable` and `restore` around it, rather than for the whole project.
- Inside a scope `Assert.Fail` is not collected: it ends the block at once, and when an
  assertion before it was collected, the scope throws that one and the `Fail` message is lost.
  An assertion that was collected lets the block go on with what it returns, `null` from a
  failed `ContainsSingle`; an exception that causes later in the block is replaced by the
  collected failure (both run on 4.5.3, 2026-12-23).
- Code that inspects a failed assertion reads `ExpectedText` and `ActualText` of
  `AssertFailedException`, not the wording of `Message`. Either is null where an assertion has
  no such value (`DoesNotContainAll` sets only `ActualText`), both as with `Assert.Fail`, and on the exception around several failures of a scope.

## Graph comparison and NativeAOT

Before choosing `AreEquivalent`, read [graph equality](references/graph-equality.md):
its static-type equality shortcuts and strictness rules determine which members
it actually checks. Use [NativeAOT guidance](references/native-aot.md) when the
test host targets AOT/trimming or an assertion's dynamic-code requirements matter.
Keep managed-host and published-native evidence distinct.

## Check a signature or a claim

`ref` is the command of the .NET tool `RefTrace` (0.14.0 or later). Run it with `dotnet tool run ref`
where the repository's tool manifest pins it, otherwise after `dotnet tool install -g RefTrace`.
Without it, read signatures and the `RequiresUnreferencedCode` and `RequiresDynamicCode` attributes
with a decompiler such as `ilspycmd`, and say so.

```sh
ref api MSTest.TestFramework 4.5.3 --type 'Microsoft.VisualStudio.TestTools.UnitTesting.Assert'
ref reflection path/to/resolved/MSTest.TestFramework.dll --json
ref aot inspect path/to/resolved/MSTest.TestFramework.dll --json
```

`ref reflection` reports catalogued call sites, not executed paths, and `ref aot inspect` can
correctly say `not-established` for a trimmable DLL. When equality semantics are uncertain, run the
selected overload with a counterexample.

`python3 scripts/verify_examples.py` runs this skill's examples and its AOT-analysis probes (no NativeAOT
publish) in temporary directories, on the SDK `examples/global.json` pins; run it after changing them.
