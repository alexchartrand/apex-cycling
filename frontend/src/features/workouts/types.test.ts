import { describe, expect, it } from "vitest";
import { categoryFilters, exportFormatsFor, workoutCategory } from "./types";

describe("workout categories", () => {
  it("a ride with a track step is track cycling", () => {
    expect(workoutCategory({ sport: "cycling", is_track: false })).toBe("cycling");
    expect(workoutCategory({ sport: "cycling", is_track: true })).toBe("track_cycling");
    expect(workoutCategory({ is_track: true })).toBe("track_cycling");
    expect(workoutCategory({ sport: "running", is_track: false })).toBe("running");
    expect(workoutCategory({ sport: "strength", is_track: false })).toBe("strength");
  });

  it("each category is one list query", () => {
    expect(categoryFilters("cycling")).toEqual({ sport: "cycling", track: false });
    expect(categoryFilters("track_cycling")).toEqual({ sport: "cycling", track: true });
    expect(categoryFilters("running")).toEqual({ sport: "running" });
    expect(categoryFilters("strength")).toEqual({ sport: "strength" });
  });

  it("a run or a gym session downloads as .fit only", () => {
    expect(exportFormatsFor("strength")).toEqual(["fit"]);
    expect(exportFormatsFor("running")).toEqual(["fit"]);
    expect(exportFormatsFor("cycling")).toEqual(["fit", "zwo", "erg", "mrc"]);
  });
});
