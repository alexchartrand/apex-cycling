import type { BestEffortPoint } from "../activities/types";
import { RUNNING_DISTANCE_KEYS, type RunningDistanceKey } from "./distances";

export interface EffortRow {
  key: RunningDistanceKey;
  point: BestEffortPoint | null;
  before: BestEffortPoint | null;
  /** % faster (positive) than `before`; null without both. */
  changePct: number | null;
}

/** One row per standard distance either period has, shortest first. Pure. */
export function effortRows(current: BestEffortPoint[], compared: BestEffortPoint[] = []): EffortRow[] {
  const now = new Map(current.map((p) => [p.distance_key, p]));
  const then = new Map(compared.map((p) => [p.distance_key, p]));
  return RUNNING_DISTANCE_KEYS.filter((key) => now.has(key) || then.has(key)).map((key) => {
    const point = now.get(key) ?? null;
    const before = then.get(key) ?? null;
    const changePct = point && before ? ((before.time_s - point.time_s) / before.time_s) * 100 : null;
    return { key, point, before, changePct };
  });
}
