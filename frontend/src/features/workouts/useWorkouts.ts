import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useActiveAthlete } from "../athletes/useActiveAthlete";
import { useCurrentMetrics, useOneRms } from "../athletes/useAthlete";
import { createWorkout, deleteWorkout, duplicateWorkout, estimateWorkout, getWorkout, listWorkouts, updateWorkout, type RunThresholds } from "./api";
import type { Workout, WorkoutFilters, WorkoutItem, WorkoutSport, WorkoutWrite } from "./types";

export function useWorkouts(filters: WorkoutFilters) {
  return useQuery({ queryKey: ["workouts", filters], queryFn: () => listWorkouts(filters), placeholderData: keepPreviousData });
}

export function useWorkout(workoutId: string | undefined) {
  return useQuery({ queryKey: ["workout", workoutId], queryFn: () => getWorkout(workoutId!), enabled: workoutId != null });
}

/** A saved workout goes into its own cache entry and the lists refetch. */
function useStoreWorkout() {
  const queryClient = useQueryClient();
  return (workout: Workout) => {
    queryClient.setQueryData(["workout", workout.id], workout);
    return queryClient.invalidateQueries({ queryKey: ["workouts"] });
  };
}

export function useSaveWorkout() {
  const store = useStoreWorkout();
  return useMutation({
    mutationFn: ({ workoutId, payload }: { workoutId?: string; payload: WorkoutWrite }) =>
      workoutId ? updateWorkout(workoutId, payload) : createWorkout(payload),
    onSuccess: store,
  });
}

export function useDuplicateWorkout() {
  const store = useStoreWorkout();
  return useMutation({ mutationFn: duplicateWorkout, onSuccess: store });
}

export function useDeleteWorkout() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: deleteWorkout,
    onSuccess: (_, workoutId) => {
      queryClient.removeQueries({ queryKey: ["workout", workoutId] });
      return queryClient.invalidateQueries({ queryKey: ["workouts"] });
    },
  });
}

/** The live chart: steps are null while the editor holds something the server would refuse. */
/** Steps' duration, TSS and profile; a run's with the active athlete's threshold pace, LTHR and max HR. */
export function useWorkoutEstimate(steps: WorkoutItem[] | null, ftpW: number | null, sport: WorkoutSport = "cycling") {
  const run = useRunThresholds();
  return useQuery({
    queryKey: ["workout-estimate", steps, ftpW, sport, sport === "running" ? run : null],
    queryFn: () => estimateWorkout(steps!, ftpW, sport, run),
    enabled: steps != null && steps.length > 0,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

/** Today's threshold pace, LTHR and max HR of the athlete on screen, for running estimates and cards. */
export function useRunThresholds(): RunThresholds {
  const athlete = useActiveAthlete();
  const metrics = useCurrentMetrics(athlete.data?.id ?? "").data;
  return {
    threshold_pace_s_per_km: metrics?.threshold_pace_s_per_km?.value ?? null,
    lthr: metrics?.lthr?.value ?? null,
    max_hr: metrics?.max_hr?.value ?? null,
  };
}

/** Today's FTP of the athlete on screen, so watt targets get an intensity; null without one. */
export function useEstimateFtp(): number | null {
  const athlete = useActiveAthlete();
  const metrics = useCurrentMetrics(athlete.data?.id ?? "");
  return metrics.data?.ftp_w?.value ?? null;
}

/** The 1RM per lift of the athlete on screen, to show % loads in kg. */
export function useActiveOneRms(): Record<string, number> {
  const athlete = useActiveAthlete();
  return useOneRms(athlete.data?.id ?? "");
}
