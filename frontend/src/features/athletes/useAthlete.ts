import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  deleteLift,
  deleteMetric,
  fetchAthlete,
  fetchCurrentMetrics,
  fetchMyAthlete,
  listLifts,
  listMetrics,
  recordLift,
  recordMetrics,
  setLeaderboardConsent,
  updateAthlete,
} from "./api";
import { latestLifts } from "./lifts";
import type { Athlete, AthleteLiftPayload, AthleteMetricPayload, AthleteUpdate } from "./types";

const MY_ATHLETE_KEY = ["athletes", "me"];

function metricsKey(athleteId: string) {
  return ["athlete-metrics", athleteId];
}

export function useMyAthlete() {
  return useQuery({
    queryKey: MY_ATHLETE_KEY,
    queryFn: fetchMyAthlete,
  });
}

/** Any athlete I have access to (a coached athlete, a managed one). */
export function useAthlete(athleteId: string) {
  return useQuery({
    queryKey: ["athletes", athleteId],
    queryFn: () => fetchAthlete(athleteId),
    enabled: athleteId !== "",
  });
}

function useCacheUpdatedAthlete() {
  const queryClient = useQueryClient();
  return (athlete: Athlete) => {
    queryClient.setQueryData(["athletes", athlete.id], athlete);
    if (queryClient.getQueryData<Athlete>(MY_ATHLETE_KEY)?.id === athlete.id) {
      queryClient.setQueryData(MY_ATHLETE_KEY, athlete);
    }
  };
}

export function useUpdateAthlete(athleteId: string) {
  const cache = useCacheUpdatedAthlete();
  return useMutation({
    mutationFn: (payload: AthleteUpdate) => updateAthlete(athleteId, payload),
    onSuccess: cache,
  });
}

/** Appear on (or leave) one club's leaderboard. */
export function useSetLeaderboardConsent(athleteId: string) {
  const cache = useCacheUpdatedAthlete();
  return useMutation({
    mutationFn: ({ clubId, optIn }: { clubId: string; optIn: boolean }) => setLeaderboardConsent(athleteId, clubId, optIn),
    onSuccess: cache,
  });
}

export function useMetricsHistory(athleteId: string) {
  return useQuery({
    queryKey: [...metricsKey(athleteId), "history"],
    queryFn: () => listMetrics(athleteId),
    enabled: athleteId.length > 0,
  });
}

export function useCurrentMetrics(athleteId: string) {
  return useQuery({
    queryKey: [...metricsKey(athleteId), "current"],
    queryFn: () => fetchCurrentMetrics(athleteId),
    enabled: athleteId.length > 0,
  });
}

/** A new FTP, threshold pace or LTHR re-scores activities (TSS), zones and estimates. */
function invalidateMetricDependents(queryClient: ReturnType<typeof useQueryClient>, athleteId: string) {
  queryClient.invalidateQueries({ queryKey: metricsKey(athleteId) });
  for (const key of ["activities", "activity", "activity-analysis", "training-load", "running-profile", "planned-sessions"]) {
    queryClient.invalidateQueries({ queryKey: [key] });
  }
}

export function useRecordMetrics(athleteId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: AthleteMetricPayload) => recordMetrics(athleteId, payload),
    onSuccess: () => invalidateMetricDependents(queryClient, athleteId),
  });
}

export function useDeleteMetric(athleteId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (metricId: string) => deleteMetric(athleteId, metricId),
    onSuccess: () => invalidateMetricDependents(queryClient, athleteId),
  });
}

function liftsKey(athleteId: string) {
  return ["athlete-lifts", athleteId];
}

/** Every recorded 1RM, newest first. */
export function useLifts(athleteId: string) {
  return useQuery({ queryKey: liftsKey(athleteId), queryFn: () => listLifts(athleteId), enabled: athleteId.length > 0 });
}

/** The 1RM in force per lift (kg), to show a % load in kg. */
export function useOneRms(athleteId: string): Record<string, number> {
  return latestLifts(useLifts(athleteId).data ?? []);
}

/** A 1RM changes the kg shown for % loads and what the AI coach reads. */
function invalidateLiftDependents(queryClient: ReturnType<typeof useQueryClient>, athleteId: string) {
  queryClient.invalidateQueries({ queryKey: liftsKey(athleteId) });
}

export function useRecordLift(athleteId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: AthleteLiftPayload) => recordLift(athleteId, payload),
    onSuccess: () => invalidateLiftDependents(queryClient, athleteId),
  });
}

export function useDeleteLift(athleteId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (liftId: string) => deleteLift(athleteId, liftId),
    onSuccess: () => invalidateLiftDependents(queryClient, athleteId),
  });
}
