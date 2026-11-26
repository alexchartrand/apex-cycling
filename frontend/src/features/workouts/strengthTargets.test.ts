import { describe, expect, it } from "vitest";
import { estimatedOneRm, latestLifts } from "../athletes/lifts";
import type { AthleteLift } from "../athletes/types";
import { loadText, strengthTargetText, type StrengthWords } from "./strengthTargets";
import type { WorkoutStep } from "./types";

const words: StrengthWords = {
  perSide: "each side",
  rest: (time) => `rest ${time}`,
  oneRm: (value) => `${value} % 1RM`,
  rir: (value) => `${value} RIR`,
  kg: "kg",
};
const number = (v: number) => String(v);

const step = (patch: Partial<WorkoutStep>): WorkoutStep => ({
  kind: "work",
  label: null,
  notes: null,
  duration_s: null,
  distance_m: null,
  laps: null,
  power: null,
  cadence: null,
  rpe: null,
  event_key: null,
  start_type: null,
  target_time_ms: null,
  gear: null,
  ...patch,
});

describe("strengthTargetText", () => {
  it("reads sets × reps, the load in kg when the 1RM is known, rest and tempo", () => {
    const squat = step({ lift: "back_squat", sets: 4, reps: 5, load: { unit: "one_rm_pct", low: 80, high: null }, rest_s: 180, tempo: "explosive up" });
    expect(strengthTargetText(squat, {}, words, number)).toEqual({ volume: "4 × 5", details: ["80 % 1RM", "rest 3:00", "explosive up"] });
    expect(strengthTargetText(squat, { back_squat: 126 }, words, number).details[0]).toBe("80 % 1RM (≈ 100 kg)");
  });

  it("handles ranges, each side, kilograms, reps in reserve and bodyweight", () => {
    const split = step({ sets: 3, reps: 8, per_side: true, load: { unit: "rir", low: 1, high: 2 }, rest_s: 90 });
    expect(strengthTargetText(split, {}, words, number)).toEqual({ volume: "3 × 8 each side", details: ["1–2 RIR", "rest 1:30"] });
    expect(loadText(step({ load: { unit: "kg", low: 60, high: 70 } }), {}, words, number)).toBe("60–70 kg");
    expect(loadText(step({ lift: "deadlift", load: { unit: "one_rm_pct", low: 70, high: 80 } }), { deadlift: 150 }, words, number)).toBe(
      "70–80 % 1RM (≈ 105–120 kg)",
    );
    expect(strengthTargetText(step({ sets: 3, reps: 5 }), {}, words, number)).toEqual({ volume: "3 × 5", details: [] });
    expect(strengthTargetText(step({ duration_s: 600 }), {}, words, number).volume).toBeNull();
    expect(strengthTargetText(step({ sets: 3, hold_s: 30, rest_s: 45 }), {}, words, number)).toEqual({ volume: "3 × 30 s", details: ["rest 0:45"] });
    expect(strengthTargetText(step({ sets: 2, hold_s: 90, per_side: true }), {}, words, number).volume).toBe("2 × 1:30 each side");
  });
});

describe("lifts", () => {
  it("estimates a 1RM from a set like the backend", () => {
    expect(estimatedOneRm(100, 5)).toBeCloseTo(116.667, 3);
    expect(estimatedOneRm(100, 3, 2)).toBe(estimatedOneRm(100, 5));
    expect(estimatedOneRm(140, 1)).toBe(140);
    expect(estimatedOneRm(60, 12)).toBeNull();
  });

  it("keeps the newest 1RM per lift", () => {
    const row = (lift_key: string, effective_date: string, one_rm_kg: number): AthleteLift => ({
      id: `${lift_key}${effective_date}`,
      lift_key,
      effective_date,
      one_rm_kg,
      source: "tested",
      set_kg: null,
      set_reps: null,
      set_rir: null,
    });
    expect(latestLifts([row("back_squat", "2026-10-02", 120), row("back_squat", "2026-09-01", 110), row("deadlift", "2026-01-01", 150)])).toEqual({
      back_squat: 120,
      deadlift: 150,
    });
  });
});
