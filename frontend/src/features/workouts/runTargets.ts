import { paceText } from "../../i18n/format";
import type { WorkoutStep } from "./types";

export interface RunTargetUnits {
  perKm: string;
  thresholdPct: string;
  lthrPct: string;
  maxHrPct: string;
  bpm: string;
}

/**
 * A pace target as the runner reads it: "4:30–4:40 /km" (faster first),
 * from % of threshold speed when the threshold pace is known, else
 * "95–100 % threshold pace". Pure.
 */
export function paceTargetText(step: WorkoutStep, thresholdPaceS: number | null, units: RunTargetUnits): string | null {
  const pace = step.pace;
  if (!pace) return null;
  const high = pace.high ?? pace.low;
  if (pace.unit === "s_per_km") {
    return high !== pace.low ? `${paceText(pace.low)}–${paceText(high)} ${units.perKm}` : `${paceText(pace.low)} ${units.perKm}`;
  }
  if (thresholdPaceS != null) {
    // % of threshold speed: the higher share is the faster pace.
    const fast = thresholdPaceS / (high / 100);
    const slow = thresholdPaceS / (pace.low / 100);
    return high !== pace.low ? `${paceText(fast)}–${paceText(slow)} ${units.perKm}` : `${paceText(slow)} ${units.perKm}`;
  }
  return high !== pace.low ? `${pace.low}–${high} ${units.thresholdPct}` : `${pace.low} ${units.thresholdPct}`;
}

export function heartRateTargetText(step: WorkoutStep, units: RunTargetUnits): string | null {
  const hr = step.heart_rate;
  if (!hr) return null;
  const span = hr.high != null && hr.high !== hr.low ? `${hr.low}–${hr.high}` : `${hr.low}`;
  const unit = hr.unit === "bpm" ? units.bpm : hr.unit === "lthr_pct" ? units.lthrPct : units.maxHrPct;
  return `${span} ${unit}`;
}
