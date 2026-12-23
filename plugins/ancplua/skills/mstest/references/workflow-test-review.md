# Review MSTest tests

The [opinionated native stack](native-stack.md)
is MSTest.Sdk 4.5.3 / MTP 2.5.3 with the SDK `Default` extension profile.

Read the named tests, their helpers and only the production context that changes
the verdict. Determine the actual runner and dependency boundary. Native MSTest
4.5.3 / MTP 2.5.3 is the checked baseline, with the consumer's resolved stack
controlling version-specific claims.

## Choose the question and evidence

| Question | Evidence to collect |
| --- | --- |
| Is this test misleading, fragile or difficult to maintain? | Read executed assertions, helpers, fixture and relevant production behavior; report concrete effects. |
| Which formal test smell applies? | Only when requested: the code that justifies the category. Native data rows, a declared integration fixture and one assertion without a message are not smells. |
| Does this assertion distinguish correct output from a plausible wrong result? | Compare the oracle with the public contract and name an accepted wrong value. |
| Would these tests miss a behavior change? | Stryker.NET over the class they cover ([command](../SKILL.md#a-test-that-counts-has-been-red)). Where it can't run, map observable outcomes to reaching tests and separate source-proven gaps from unexecuted hypotheses. |
| Do these tests verify this fix or feature? | Bind focused passing and failing evidence to revisions or reproducible patches. |

## Oracle and assertion checks

Map uncertain behavior explicitly when needed:
`contract -> input or sequence -> observable result -> named case -> assertion`.

- Trace each significant expectation through custom assertions, fixture
  callbacks, and child reports before concluding a test has no checks. Report an
  unawaited assertion or swallowed required failure as a false-pass defect.
- Derive expected values from requirements, protocol semantics, or independently
  specified examples rather than re-running the production routine under test.
  For configuration defaults, arrange an absent override and assert the expected
  default directly.
- Assert required preconditions before checking their properties: an `if` guard
  that silently skips an assertion permits a false pass. Distinguish an
  intentionally absent result from a required observation that never arrived.
- Check type, exact identity, order, uniqueness, and absence only where the
  contract makes them observable; one precise equality assertion can fully
  verify a behavior without assertion quotas.
- Use native data rows with stable labels (`ArgumentsDisplayName` where
  supported) for independent scenarios rather than hiding unrelated cases in one
  loop; await observable conditions with bounded timeouts and cancellation
  instead of fixed sleeps.

## Lifetime, seams, and fault probes

Review lifetime and isolation at the relevant scope: data-row mutable state,
base/derived setup, shared publication, invocation cancellation and cleanup of
owned work (see [lifecycle](lifecycle.md)). Real infrastructure is appropriate
when it is the declared boundary; a shared immutable fixture or coherent
end-to-end workflow is not itself a defect. Trace a suspected static dependency
or coupling to a concrete testing obstacle before introducing a seam, interface,
or injected clock.

When failure sensitivity is uncertain and execution is in scope, introduce one
buildable, relevant fault (restore the defect or substitute a plausible wrong
output) with assertions intact and confirm the expected failing case and
diagnostic. Do it in a worktree of its own, so the reviewed checkout stays as it is
([a test that counts](../SKILL.md#a-test-that-counts-has-been-red)).
A compiler error, unrelated setup failure, or killed process does not prove
assertion sensitivity.

Report confirmed findings by impact, with file/line evidence, the accepted wrong
behavior or likely race, and a native replacement. Keep static findings,
unverified fault hypotheses, detected faults, and corrected passes distinct;
coverage percentages alone establish none of them. Clean code can receive a
clean report. The reviewed checkout stays as it is unless edits are requested;
a fault probe or a Stryker.NET run belongs in a copy.
