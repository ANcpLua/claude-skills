using System;
using System.Collections.Generic;
using System.Linq;

// An estimate is exactly one of three facts about the effort a piece of work needs.
// The cases are small immutable values; the union stores each one boxed in its object
// field, which is fine here because estimates are built once per plan, not per frame.
public readonly record struct Exactly(TimeSpan Time);
public readonly record struct Between(TimeSpan Best, TimeSpan Worst);
public readonly record struct Unknown;

// Members on the union keep the algebra next to the data: Then composes work done one
// after another, Alongside composes work done side by side, Zero is the identity of both.
public readonly union Estimate(Exactly, Between, Unknown)
{
    // A static field boxes the identity once; a `=> new Exactly(...)` property would box per call.
    public static readonly Estimate Zero = new Exactly(TimeSpan.Zero);

    public static Estimate Days(double best, double worst) =>
        FromBounds(TimeSpan.FromDays(best), TimeSpan.FromDays(worst));

    public Estimate Then(Estimate next) => (Bounds, next.Bounds) switch
    {
        ({ } first, { } second) => FromBounds(first.Best + second.Best, first.Worst + second.Worst),
        _ => new Unknown(),
    };

    public Estimate Alongside(Estimate other) => (Bounds, other.Bounds) switch
    {
        ({ } left, { } right) => FromBounds(Later(left.Best, right.Best), Later(left.Worst, right.Worst)),
        _ => new Unknown(),
    };

    public TimeSpan? Worst => Bounds?.Worst;

    public override string ToString() => this switch
    {
        Exactly exactly => $"{WholeDays(exactly.Time)} days",
        Between between => $"{WholeDays(between.Best)}-{WholeDays(between.Worst)} days",
        Unknown => "unknown",
        null => "uninitialized", // ToString must not throw (CA1065); every computation still does.
    };

    // The one place that interprets every case: the pair switches above only combine the
    // projected bounds, so a new case fails this switch (CS8509) instead of hiding behind `_`.
    private (TimeSpan Best, TimeSpan Worst)? Bounds => this switch
    {
        Exactly exactly => (exactly.Time, exactly.Time),
        Between between => (between.Best, between.Worst),
        Unknown => null,
        null => throw Uninitialized(),
    };

    private static Estimate FromBounds(TimeSpan best, TimeSpan worst) =>
        best == worst ? new Exactly(best) : new Between(best, worst);

    private static TimeSpan Later(TimeSpan left, TimeSpan right) => left > right ? left : right;

    private static int WholeDays(TimeSpan time) => (int)Math.Ceiling(time.TotalDays);

    private static InvalidOperationException Uninitialized() => new("Estimate was not initialized.");
}

// A work item finishes after all prerequisites (in parallel), then its own effort.
public sealed record WorkItem(string Name, Estimate Effort, IReadOnlyList<WorkItem> Prerequisites)
{
    public Estimate Completion => Prerequisites
        .Select(prerequisite => prerequisite.Completion)
        .Aggregate(Estimate.Zero, (ready, next) => ready.Alongside(next))
        .Then(Effort);
}

public static class WorkPlan
{
    // Known finishes first, earliest worst case first; unknown finishes last.
    public static IEnumerable<string> Schedule(IEnumerable<WorkItem> items) => items
        .Select(item => (item.Name, item.Completion))
        .OrderBy(entry => entry.Completion.Worst ?? TimeSpan.MaxValue)
        .Select(entry => $"{entry.Name,-20}: {entry.Completion}");
}
