import type { AthleteLift } from "./types";

/** Epley is trusted up to about ten reps to failure (backend `workouts/lifts.py`). */
export const MAX_ESTIMATE_REPS = 10;

/** The 1RM a set points to: Epley on reps + reps in reserve; null out of range. Pure. */
export function estimatedOneRm(kg: number, reps: number, rir = 0): number | null {
  const toFailure = reps + rir;
  if (!(kg > 0) || toFailure < 1 || toFailure > MAX_ESTIMATE_REPS) return null;
  return toFailure === 1 ? kg : kg * (1 + toFailure / 30);
}

/** The newest 1RM per lift key. Pure. */
export function latestLifts(rows: AthleteLift[]): Record<string, number> {
  const out: Record<string, number> = {};
  const sorted = [...rows].sort((a, b) => a.effective_date.localeCompare(b.effective_date));
  for (const row of sorted) out[row.lift_key] = row.one_rm_kg;
  return out;
}
