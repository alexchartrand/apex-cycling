import { describe, expect, it } from "vitest";
import type { BestEffortPoint } from "../activities/types";
import { effortRows } from "./pace";

const point = (distance_key: string, distance_m: number, time_s: number): BestEffortPoint => ({
  distance_key,
  distance_m,
  time_s,
  activity_id: "a",
  start_time: "2026-06-01T07:00:00Z",
});

describe("effortRows", () => {
  it("lines periods up by distance, shortest first, with the change", () => {
    const rows = effortRows([point("5k", 5000, 1200), point("1k", 1000, 220)], [point("5k", 5000, 1250), point("10k", 10000, 2600)]);
    expect(rows.map((r) => r.key)).toEqual(["1k", "5k", "10k"]);
    expect(rows[1].changePct).toBeCloseTo(4);
    expect(rows[0].changePct).toBeNull();
    expect(rows[2].point).toBeNull();
  });
});
