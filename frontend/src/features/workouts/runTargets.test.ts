import { describe, expect, it } from "vitest";
import { heartRateTargetText, paceTargetText } from "./runTargets";
import type { WorkoutStep } from "./types";

const units = { perKm: "/km", thresholdPct: "% threshold", lthrPct: "% LTHR", maxHrPct: "% max HR", bpm: "bpm" };
const step = (patch: Partial<WorkoutStep>) => ({ kind: "work", ...patch }) as WorkoutStep;

describe("run target texts", () => {
  it("reads paces faster first", () => {
    expect(paceTargetText(step({ pace: { unit: "s_per_km", low: 270, high: 280 } }), null, units)).toBe("4:30–4:40 /km");
    expect(paceTargetText(step({ pace: { unit: "threshold_pct", low: 95, high: 100 } }), 250, units)).toBe("4:10–4:23 /km");
    expect(paceTargetText(step({ pace: { unit: "threshold_pct", low: 100, high: null } }), 250, units)).toBe("4:10 /km");
    expect(paceTargetText(step({ pace: { unit: "threshold_pct", low: 95, high: 100 } }), null, units)).toBe("95–100 % threshold");
    expect(paceTargetText(step({}), 250, units)).toBeNull();
  });

  it("reads heart rates", () => {
    expect(heartRateTargetText(step({ heart_rate: { unit: "bpm", low: 140, high: 150 } }), units)).toBe("140–150 bpm");
    expect(heartRateTargetText(step({ heart_rate: { unit: "lthr_pct", low: 80, high: null } }), units)).toBe("80 % LTHR");
  });
});
