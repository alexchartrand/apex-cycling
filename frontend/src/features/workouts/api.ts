import { apiFetch } from "../../api/client";
import { downloadFile } from "../../api/download";
import type { ExportFormat, Workout, WorkoutEstimate, WorkoutFilters, WorkoutItem, WorkoutSport, WorkoutSummary, WorkoutWrite } from "./types";

/** A runner's numbers the estimate of a run uses (null = unknown). */
export interface RunThresholds {
  threshold_pace_s_per_km: number | null;
  lthr: number | null;
  max_hr: number | null;
}

export function listWorkouts(filters: WorkoutFilters): Promise<WorkoutSummary[]> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  const query = params.toString();
  return apiFetch<WorkoutSummary[]>(query ? `/workouts?${query}` : "/workouts");
}

export function getWorkout(workoutId: string): Promise<Workout> {
  return apiFetch<Workout>(`/workouts/${workoutId}`);
}

export function createWorkout(payload: WorkoutWrite): Promise<Workout> {
  return apiFetch<Workout>("/workouts", { method: "POST", body: JSON.stringify(payload) });
}

export function updateWorkout(workoutId: string, payload: Partial<WorkoutWrite>): Promise<Workout> {
  return apiFetch<Workout>(`/workouts/${workoutId}`, { method: "PATCH", body: JSON.stringify(payload) });
}

export function deleteWorkout(workoutId: string): Promise<void> {
  return apiFetch<void>(`/workouts/${workoutId}`, { method: "DELETE" });
}

export function duplicateWorkout(workoutId: string): Promise<Workout> {
  return apiFetch<Workout>(`/workouts/${workoutId}/duplicate`, { method: "POST" });
}

/** Duration, TSS and profile of steps being edited; stores nothing. */
export function estimateWorkout(
  steps: WorkoutItem[],
  ftpW: number | null,
  sport: WorkoutSport = "cycling",
  run?: RunThresholds,
): Promise<WorkoutEstimate> {
  return apiFetch<WorkoutEstimate>("/workouts/estimate", {
    method: "POST",
    body: JSON.stringify({ steps, ftp_w: ftpW, sport, ...(sport === "running" ? run : {}) }),
  });
}

/** The workout as a file, with the FTP and bests of `athleteId` as of today. */
export function downloadWorkout(workoutId: string, format: ExportFormat, athleteId: string | undefined): Promise<void> {
  const query = athleteId ? `?athlete_id=${athleteId}` : "";
  return downloadFile(`/workouts/${workoutId}/export/${format}${query}`, `workout.${format}`);
}
