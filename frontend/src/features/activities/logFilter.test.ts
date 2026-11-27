import { describe, expect, it } from "vitest";
import { SPORTS } from "../sports/registry";
import { ACTIVITY_TYPES } from "./activityTypes";
import { chipSports, FILTER_GROUPS, sportState, toggleSport } from "./logFilter";
import type { ActivityType } from "./types";

const set = (...types: ActivityType[]) => new Set(types);

describe("log filter", () => {
  it("puts every type in exactly one menu group", () => {
    const listed = FILTER_GROUPS.flatMap((group) => group.types);
    expect([...listed].sort()).toEqual([...ACTIVITY_TYPES].sort());
    expect(FILTER_GROUPS.find((group) => group.key === "other")?.types).toContain("swimming");
  });

  it("offers chips only for the athlete's sports, and none for a single sport", () => {
    expect(chipSports(new Set(["strength", "track_cycling"]))).toEqual(["track_cycling", "strength"]);
    expect(chipSports(new Set(["running"]))).toEqual([]);
    expect(chipSports(new Set(SPORTS))).toEqual(SPORTS);
  });

  it("reads a sport as on, partly on or off", () => {
    expect(sportState(null, "running")).toBe("off");
    expect(sportState(set("running", "trail_running", "treadmill"), "running")).toBe("on");
    expect(sportState(set("trail_running"), "running")).toBe("partial");
    expect(sportState(set("strength"), "running")).toBe("off");
  });

  it("adds a sport's types, completes a partial one, and removes a full one", () => {
    expect(toggleSport(null, "cycling")).toEqual(set("cycling", "indoor_cycling"));
    expect(toggleSport(set("indoor_cycling", "strength"), "cycling")).toEqual(set("indoor_cycling", "strength", "cycling"));
    expect(toggleSport(set("cycling", "indoor_cycling", "strength"), "cycling")).toEqual(set("strength"));
    expect(toggleSport(set("cycling", "indoor_cycling"), "cycling")).toBeNull();
  });
});
