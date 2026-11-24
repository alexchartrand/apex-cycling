export interface Athlete {
  id: string;
  user_id: string | null;
  /** The clubs whose roster the athlete is on (a managed athlete is on one). */
  club_ids: string[];
  display_name: string;
  birthdate: string | null;
  sex: Sex | null;
  height_cm: number | null;
  /** The sports they do (`features/sports/registry.ts`); null = not chosen, guessed from the data. */
  sports?: string[] | null;
  /** UCI age category code (U11…U23, ELITE, M30, M35…), from the birthdate. */
  category: string | null;
  /** The clubs, among club_ids, whose leaderboard the athlete's best times show on (their own choice). */
  leaderboard_club_ids: string[];
}

export type Sex = "female" | "male";

export interface AthleteUpdate {
  display_name?: string;
  birthdate?: string | null;
  sex?: Sex | null;
  height_cm?: number | null;
  sports?: string[] | null;
}

export const METRIC_FIELDS = ["weight_kg", "ftp_w", "max_hr", "resting_hr", "threshold_pace_s_per_km", "lthr"] as const;
export type MetricField = (typeof METRIC_FIELDS)[number];

/** One dated measurement; any subset of the values may be recorded. */
export type AthleteMetric = { id: string; effective_date: string } & Record<MetricField, number | null>;

export type AthleteMetricPayload = { effective_date: string } & Partial<Record<MetricField, number>>;

export interface DatedValue {
  value: number;
  effective_date: string;
}

/** Each value as of `on`: the latest recorded on or before it, with its date. */
export type CurrentMetrics = { on: string } & Record<MetricField, DatedValue | null>;
