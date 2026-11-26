import type { WorkoutStep } from "./types";

export interface StrengthWords {
  perSide: string;
  /** "rest {{time}}" with the time filled in. */
  rest: (time: string) => string;
  oneRm: (value: string) => string;
  rir: (value: string) => string;
  kg: string;
}

/** A plate pair is 2.5 kg: a % of 1RM is shown to the nearest one. */
export const KG_STEP = 2.5;

const span = (low: number, high: number | null | undefined, number: (v: number) => string) =>
  high != null && high !== low ? `${number(low)}–${number(high)}` : number(low);

const restClock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

/** "80 % 1RM (≈ 100 kg)", "60 kg", "2 RIR"; the kg of a % only with the lift's 1RM. Pure. */
export function loadText(step: WorkoutStep, oneRms: Record<string, number>, words: StrengthWords, number: (v: number) => string): string | null {
  const load = step.load;
  if (!load) return null;
  if (load.unit === "kg") return `${span(load.low, load.high, number)} ${words.kg}`;
  if (load.unit === "rir") return words.rir(span(load.low, load.high, number));
  const text = words.oneRm(span(load.low, load.high, number));
  const oneRm = step.lift ? oneRms[step.lift] : undefined;
  if (!oneRm) return text;
  const kg = (pct: number) => Math.round((oneRm * pct) / 100 / KG_STEP) * KG_STEP;
  return `${text} (≈ ${span(kg(load.low), load.high != null ? kg(load.high) : null, number)} ${words.kg})`;
}

/**
 * A gym exercise as read: the volume ("4 × 5", "3 × 8 each side", "3 × 30 s") and the
 * rest of it (load, rest, tempo). Null volume for a step that isn't one. Pure.
 */
export function strengthTargetText(
  step: WorkoutStep,
  oneRms: Record<string, number>,
  words: StrengthWords,
  number: (v: number) => string,
): { volume: string | null; details: string[] } {
  const hold = step.hold_s == null ? null : step.hold_s < 60 ? `${step.hold_s} s` : restClock(step.hold_s);
  const counts = [step.sets, step.reps, hold].filter((n): n is number | string => n != null);
  const volume = counts.length > 0 ? `${counts.join(" × ")}${step.per_side ? ` ${words.perSide}` : ""}` : null;
  const details = [
    loadText(step, oneRms, words, number),
    step.rest_s ? words.rest(restClock(step.rest_s)) : null,
    step.tempo ?? null,
  ].filter((part): part is string => part != null && part !== "");
  return { volume, details };
}
