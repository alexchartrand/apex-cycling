import type { StandardEventKey } from "../records/types";

/** Mirrors backend `workouts/schemas.py`. */
export type StepKind = "warmup" | "work" | "recovery" | "cooldown";
export const STEP_KINDS: StepKind[] = ["warmup", "work", "recovery", "cooldown"];

export type WorkoutSource = "mine" | "coach" | "preset";
/** What a workout is for: it decides its targets, estimate and file formats. */
export type WorkoutSport = "cycling" | "running" | "strength";
export const WORKOUT_SPORTS: WorkoutSport[] = ["cycling", "running", "strength"];

/** The library's kinds of workout: a ride with a track step is track cycling. */
export type WorkoutCategory = "cycling" | "track_cycling" | "running" | "strength";
export const WORKOUT_CATEGORIES: WorkoutCategory[] = ["cycling", "track_cycling", "running", "strength"];

export function workoutCategory(workout: { sport?: WorkoutSport; is_track: boolean }): WorkoutCategory {
  const sport = workout.sport ?? "cycling";
  return sport === "cycling" && workout.is_track ? "track_cycling" : sport;
}

/** The list query that keeps one category. */
export function categoryFilters(category: WorkoutCategory): Pick<WorkoutFilters, "sport" | "track"> {
  if (category === "track_cycling") return { sport: "cycling", track: true };
  if (category === "cycling") return { sport: "cycling", track: false };
  return { sport: category };
}
/** The downloadable files: head units, Zwift, ERG apps in watts or % FTP. */
export const EXPORT_FORMATS = ["fit", "zwo", "erg", "mrc"] as const;
export type ExportFormat = (typeof EXPORT_FORMATS)[number];

/** The files a workout of this sport downloads as: a run or a gym session is a watch (.fit) workout only. */
export function exportFormatsFor(sport: WorkoutSport | undefined): readonly ExportFormat[] {
  return sport === "running" || sport === "strength" ? ["fit"] : EXPORT_FORMATS;
}

export interface PowerTarget {
  unit: "ftp_pct" | "watts";
  low: number;
  /** Null for a single value. */
  high: number | null;
}

/**
 * A running pace: % of threshold *speed* (105 = faster than threshold), or
 * seconds per km with `low` the faster end (270–280 = 4:30–4:40/km).
 */
export interface PaceTarget {
  unit: "threshold_pct" | "s_per_km";
  low: number;
  high: number | null;
}

export interface HeartRateTarget {
  unit: "lthr_pct" | "max_hr_pct" | "bpm";
  low: number;
  high: number | null;
}

export interface CadenceTarget {
  low: number;
  high: number | null;
}

/** The lifts a gym step can name (backend `workouts/lifts.py`; keys are never renamed). */
export const LIFT_KEYS = [
  "back_squat",
  "front_squat",
  "deadlift",
  "trap_bar_deadlift",
  "romanian_deadlift",
  "hip_thrust",
  "bulgarian_split_squat",
  "step_up",
  "leg_press",
  "bench_press",
  "overhead_press",
  "row",
  "pull_up",
  "power_clean",
  "hang_clean",
] as const;
export type LiftKey = (typeof LIFT_KEYS)[number];

/** A gym load: % of the lift's 1RM, kilograms, or reps in reserve (the athlete picks the weight). */
export interface LoadTarget {
  unit: "one_rm_pct" | "kg" | "rir";
  low: number;
  high: number | null;
}

/** Teeth only: a library workout belongs to no athlete, so it can't name a saved gear. */
export interface GearRatio {
  chainring_teeth: number;
  cog_teeth: number;
}

/** At most one of duration/distance/laps; none = open (lap button), or the event's distance when it has one. */
export interface WorkoutStep {
  type?: "step";
  kind: StepKind;
  label: string | null;
  notes: string | null;
  duration_s: number | null;
  distance_m: number | null;
  laps: number | null;
  power: PowerTarget | null;
  cadence: CadenceTarget | null;
  pace?: PaceTarget | null;
  heart_rate?: HeartRateTarget | null;
  rpe: number | null;
  event_key: StandardEventKey | null;
  start_type: "standing" | "flying" | null;
  target_time_ms: number | null;
  gear: GearRatio | null;
  /** Gym: one exercise, sets × reps (or × `hold_s` seconds for a plank-like hold; each side when `per_side`) at a load, rests between sets, a plain-words tempo. */
  lift?: LiftKey | null;
  sets?: number | null;
  reps?: number | null;
  hold_s?: number | null;
  per_side?: boolean | null;
  load?: LoadTarget | null;
  rest_s?: number | null;
  tempo?: string | null;
  /** The effort of a test: an FTP test on a ride (a done plan linked to a powered ride suggests an FTP from it),
   * a threshold-pace test on a run (`run_*`: a done plan linked to a run suggests a threshold pace). */
  test?: FtpTest | null;
}

export const RIDE_TESTS = ["ramp", "20min", "8min"] as const;
export const RUN_TESTS = ["run_30min", "run_5k", "run_3k"] as const;
export const FTP_TESTS = [...RIDE_TESTS, ...RUN_TESTS] as const;
export type FtpTest = (typeof FTP_TESTS)[number];

/** The test protocols a workout of `sport` may mark (none for the gym). */
export function testsFor(sport: WorkoutSport): readonly FtpTest[] {
  return sport === "cycling" ? RIDE_TESTS : sport === "running" ? RUN_TESTS : [];
}

/** A repeat inside a repeat holds steps only: nesting stops at one level. */
export interface InnerRepeat {
  type: "repeat";
  count: number;
  steps: WorkoutStep[];
}

export interface RepeatBlock {
  type: "repeat";
  count: number;
  steps: (WorkoutStep | InnerRepeat)[];
}

export type WorkoutItem = WorkoutStep | RepeatBlock;

export interface ProfileSegment {
  start_s: number;
  duration_s: number;
  kind: StepKind;
  label: string | null;
  /** Fraction of FTP the estimate uses (from power, else the RPE); null = unrated. */
  intensity: number | null;
  power_low: number | null;
  power_high: number | null;
  is_track: boolean;
  /** Running: the pace target as shares of threshold speed. */
  pace_low?: number | null;
  pace_high?: number | null;
}

export interface WorkoutEstimate {
  /** Leaves out open steps (`open_steps` counts them). */
  duration_s: number;
  tss: number | null;
  unrated_s: number;
  open_steps: number;
  segments: ProfileSegment[];
}

export interface WorkoutSummary {
  id: string;
  source: WorkoutSource;
  name: string;
  description: string | null;
  tags: string[];
  sport?: WorkoutSport;
  is_track: boolean;
  duration_s: number;
  tss: number | null;
  owner_name: string | null;
  can_edit: boolean;
  created_at: string | null;
}

export interface Workout extends WorkoutSummary {
  steps: WorkoutItem[];
  estimate: WorkoutEstimate;
}

export interface WorkoutWrite {
  name: string;
  description: string | null;
  tags: string[];
  sport: WorkoutSport;
  steps: WorkoutItem[];
}

export interface WorkoutFilters {
  q?: string;
  tag?: string;
  track?: boolean;
  sport?: WorkoutSport;
  source?: WorkoutSource;
  min_duration_s?: number;
  max_duration_s?: number;
}

export function isRepeat(item: WorkoutItem | InnerRepeat | WorkoutStep): item is RepeatBlock | InnerRepeat {
  return item.type === "repeat";
}

/** Watt targets need the athlete's FTP before they count in the estimate. */
export function hasWattTargets(items: (WorkoutItem | InnerRepeat)[]): boolean {
  return items.some((item) => (isRepeat(item) ? hasWattTargets(item.steps) : item.power?.unit === "watts"));
}

/** A step with a standard event: something the timing can score once the session is linked. */
export function hasTrackEvents(items: (WorkoutItem | InnerRepeat)[]): boolean {
  return items.some((item) => (isRepeat(item) ? hasTrackEvents(item.steps) : item.event_key != null));
}

/** "50×15": how a gear is written, and the key a plan's matched gear labels use. */
export const gearKey = (chainring: number, cog: number) => `${chainring}×${cog}`;
