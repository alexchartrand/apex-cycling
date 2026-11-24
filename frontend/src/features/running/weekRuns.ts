import type { Activity } from "../activities/types";

/** How many runs and how far, for a list of runs. Pure. */
export function weekRuns(runs: Pick<Activity, "distance_m">[]): { runs: number; distanceM: number } {
  return { runs: runs.length, distanceM: runs.reduce((total, run) => total + (run.distance_m ?? 0), 0) };
}
