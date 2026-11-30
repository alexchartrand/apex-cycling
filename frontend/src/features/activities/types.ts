export type ActivitySource = "upload" | "intervals_icu" | "strava";

/** What kind of training an activity is (backend `app/activities/kinds.py`). */
export type ActivityType =
  | "cycling"
  | "track_cycling"
  | "indoor_cycling"
  | "running"
  | "trail_running"
  | "treadmill"
  | "strength"
  | "swimming"
  | "hiking"
  | "skiing"
  | "rowing"
  | "climbing"
  | "mountaineering"
  | "other";

export interface Activity {
  id: string;
  athlete_id: string;
  source: ActivitySource;
  name: string | null;
  sport: string | null;
  activity_type: ActivityType;
  /** The athlete chose the type; otherwise it follows the source (track cycling while linked to a session). */
  activity_type_manual: boolean;
  start_time: string;
  elapsed_s: number;
  moving_s: number | null;
  distance_m: number | null;
  elevation_gain_m: number | null;
  has_power: boolean;
  has_heart_rate: boolean;
  has_cadence: boolean;
  avg_power_w: number | null;
  max_power_w: number | null;
  normalized_power_w: number | null;
  /** Running: normalized and average grade-adjusted speed (m/s). */
  ngp_mps?: number | null;
  avg_gap_mps?: number | null;
  tss: number | null;
  avg_heart_rate: number | null;
  max_heart_rate: number | null;
  avg_cadence: number | null;
  max_cadence?: number | null;
  avg_speed_mps: number | null;
  max_speed_mps?: number | null;
  notes: string | null;
  rpe: number | null;
  file_format: string | null;
  created_at: string;
  /** The sqorz session this ride contains, if linked. */
  external_event_id: string | null;
  /** Where the ride lives at its source (Strava requires linking back). */
  external_url: string | null;
  /** Seconds added to the device's clock to get sqorz time. */
  clock_offset_s: number;
  session_link_manual: boolean;
  /** The gear ridden (an unlinked ride's own; a linked one uses its session's). */
  gear_setup_id: string | null;
}

export type UploadStatus = "created" | "duplicate" | "failed";

export interface UploadResult {
  filename: string;
  status: UploadStatus;
  activity: Activity | null;
  error: string | null;
}

export interface ActivityUpdate {
  name?: string | null;
  notes?: string | null;
  rpe?: number | null;
  /** null goes back to the detected type. */
  activity_type?: ActivityType | null;
}

export interface ActivityStreams {
  sample_count: number;
  point_count: number;
  time_s: (number | null)[];
  power_w: (number | null)[] | null;
  heart_rate: (number | null)[] | null;
  cadence: (number | null)[] | null;
  speed_mps: (number | null)[] | null;
  distance_m: (number | null)[] | null;
  altitude_m: (number | null)[] | null;
  /** Running dynamics (a running watch, chest strap or footpod). */
  stride_length_m?: (number | null)[] | null;
  vertical_oscillation_mm?: (number | null)[] | null;
  ground_contact_ms?: (number | null)[] | null;
  vertical_ratio_pct?: (number | null)[] | null;
}

export interface ZoneDistribution {
  limits: number[];
  seconds: number[];
}

export interface ActivityAnalysis {
  ftp_w: number | null;
  weight_kg: number | null;
  max_hr: number | null;
  intensity_factor: number | null;
  variability_index: number | null;
  avg_power_w_per_kg: number | null;
  normalized_power_w_per_kg: number | null;
  work_kj: number | null;
  power_zones: ZoneDistribution | null;
  hr_zones: ZoneDistribution | null;
  power_curve: { duration_s: number; power_w: number }[];
  /** Running: thresholds that day, time in pace zones (limits in m/s) and the run's best efforts. */
  threshold_pace_s_per_km?: number | null;
  lthr?: number | null;
  pace_zones?: ZoneDistribution | null;
  /** What the heart-rate zones are shares of. */
  hr_zone_basis?: "max_hr" | "lthr";
  best_efforts?: BestEffort[];
  /** A ride without a cadence sensor on a known fixed gear: cadence from the recorded speed. */
  est_avg_cadence_rpm?: number | null;
  est_max_cadence_rpm?: number | null;
}

/** The fastest time over a standard running distance (`RUNNING_DISTANCES` keys, backend `analysis/running.py`). */
export interface BestEffort {
  distance_key: string;
  distance_m: number;
  time_s: number;
}

export interface BestEffortPoint extends BestEffort {
  activity_id: string;
  start_time: string;
}

export interface RunningProfile {
  days: number;
  best_efforts: BestEffortPoint[];
  critical_speed: { cs_mps: number; d_prime_m: number; r_squared: number; points: number } | null;
  threshold_pace_current_s_per_km: number | null;
  threshold_pace_suggestion: ThresholdPaceSuggestion | null;
  lthr_current?: number | null;
  /** The newest done 30-minute test's heart rate over its best 20 minutes, when it differs from `lthr_current`. */
  lthr_suggestion?: { lthr: number; source_plan_id: string; source_activity_id: string; source_date: string } | null;
  predictions: { distance_key: string; distance_m: number; time_s: number; source_key: string }[];
}

export interface SessionSuggestion {
  external_event_id: string | null;
  event_name: string | null;
  clock_offset_s: number | null;
  correlation: number | null;
  margin: number | null;
  laps_used: number | null;
  confident: boolean;
}

export interface PowerCurvePoint {
  duration_s: number;
  power_w: number;
  activity_id: string;
  start_time: string;
}

export interface CriticalPower {
  cp_w: number;
  w_prime_j: number;
  r_squared: number;
  /** Efforts between 3 and 20 minutes the line went through. */
  points: number;
}

export interface FtpSuggestion {
  ftp_w: number;
  /** best_20min: 95 % of `source_power_w` over `source_duration_s`; best_60min: the best hour itself (when higher);
   * critical_power: 96 % of `cp_w` (no 20-minute effort). */
  basis?: "best_20min" | "best_60min" | "critical_power" | "ramp_test" | "test_8min" | "test_20min";
  source_duration_s: number | null;
  source_activity_id: string | null;
  source_power_w: number | null;
  /** A planned test's result: the plan and its day. */
  source_plan_id?: string | null;
  source_date?: string | null;
  cp_w?: number | null;
  cp_r_squared?: number | null;
  cp_points?: number | null;
}

/** What the recent power says about threshold; each part is null when the data can't support it. */
export interface PowerProfile {
  days: number;
  critical_power: CriticalPower | null;
  ftp_current_w: number | null;
  /** From the rides that weren't indoors. */
  ftp_suggestion: FtpSuggestion | null;
  /** The indoor FTP in force; null = none set, the regular FTP applies on a trainer. */
  indoor_ftp_current_w?: number | null;
  /** From indoor rides, against the indoor FTP (else the regular one). */
  indoor_ftp_suggestion?: FtpSuggestion | null;
  lthr_current?: number | null;
  /** 95 % of the newest done 20-minute FTP test's heart rate over its best 20 minutes, when it differs from `lthr_current`. */
  lthr_suggestion?: { lthr: number; source_plan_id: string; source_activity_id: string; source_date: string } | null;
}

export interface TrainingLoadDay {
  day: string;
  tss: number;
  ctl: number;
  atl: number;
  tsb: number;
}

export interface TrainingLoad {
  days: TrainingLoadDay[];
  unrated_activities: number;
}

export interface WeeklyTypeLoad {
  activity_type: ActivityType;
  seconds: number;
  tss: number;
}

/** One Monday-start week; kinds with nothing that week are left out. */
export interface WeeklyLoad {
  week_start: string;
  types: WeeklyTypeLoad[];
}

export type RunStatus = "pending" | "success" | "failed";

export interface SyncRun {
  status: RunStatus;
  requested_at: string;
  completed_at: string | null;
  error_message: string | null;
  imported_count: number | null;
}

export interface IntervalsStatus {
  connected: boolean;
  active: boolean;
  intervals_athlete_id: string | null;
  intervals_athlete_name: string | null;
  last_synced_at: string | null;
  runs: SyncRun[];
  /** Planned workouts are put on the athlete's Intervals.icu calendar. */
  push_plans: boolean;
  /** Plans whose last push failed (they are retried). */
  push_failures: number;
}

export interface StravaStatus {
  available: boolean;
  connected: boolean;
  active: boolean;
  strava_athlete_name: string | null;
  last_synced_at: string | null;
  runs: SyncRun[];
}

export interface ThresholdPaceSuggestion {
  threshold_pace_s_per_km: number;
  /** critical_speed: 95 % of CS; riegel: one-hour pace from the best effort nearest an hour;
   * test_*: a done planned threshold test (`source_*`: the plan, run, day and what the run did). */
  basis: "critical_speed" | "riegel" | "test_30min" | "test_5k" | "test_3k";
  source_plan_id?: string | null;
  source_activity_id?: string | null;
  source_date?: string | null;
  source_distance_key?: string | null;
  source_time_s?: number | null;
  source_pace_s_per_km?: number | null;
}
