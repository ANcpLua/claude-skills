using System;

internal static class EstimateExamples
{
    public static void Verify()
    {
        var requirements = new WorkItem("Gather requirements", Estimate.Days(2, 2), []);
        var api = new WorkItem("Design API", Estimate.Days(3, 5), [requirements]);
        var database = new WorkItem("Design database", Estimate.Days(4, 4), [requirements]);
        var deployment = new WorkItem("Deployment", new Unknown(), [api, database]);

        foreach (var line in WorkPlan.Schedule([deployment, database, api, requirements]))
        {
            Console.WriteLine(line);
        }

        Require(requirements.Completion is Exactly { Time.Days: 2 }, "Exact estimate without prerequisites");
        Require(api.Completion is Between { Best.Days: 5, Worst.Days: 7 }, "Sequential composition");
        Require(database.Completion is Exactly { Time.Days: 6 }, "Exact sequential composition");
        Require(deployment.Completion is Unknown && deployment.Completion.Worst is null, "Unknown absorbs");
        Require(Estimate.Days(3, 5).Alongside(Estimate.Days(4, 4)) is Between { Best.Days: 4, Worst.Days: 5 },
            "Parallel composition takes the later bound");
        Require(Estimate.Zero.Then(Estimate.Days(1, 3)) is Between { Best.Days: 1, Worst.Days: 3 }, "Zero is the identity");
        Require(Estimate.Days(2, 2).Then(Estimate.Days(1, 1)).ToString() == "3 days", "Text of an exact estimate");
        Require(default(Estimate).ToString() == "uninitialized", "Text of a default estimate");
        RequireThrows(() => _ = default(Estimate).Worst, "Estimate was not initialized.");
        RequireThrows(() => Estimate.Zero.Then(default), "Estimate was not initialized.");
        Console.WriteLine("work-estimate-schedule-and-default-verified");
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }

    private static void RequireThrows(Action action, string message)
    {
        try { action(); }
        catch (InvalidOperationException exception) when (exception.Message == message) { return; }
        throw new InvalidOperationException("Expected InvalidOperationException: " + message);
    }
}
