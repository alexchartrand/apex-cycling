import { useQuery } from "@tanstack/react-query";
import { getPaceCurve, getRunningProfile } from "./api";

export function useRunningProfile(athleteId: string, days: number) {
  return useQuery({
    queryKey: ["running-profile", athleteId, days],
    queryFn: () => getRunningProfile(athleteId, days),
    enabled: athleteId !== "",
  });
}

export function usePaceCurve(athleteId: string, range: { start?: string; end?: string }, enabled = true) {
  return useQuery({
    queryKey: ["pace-curve", athleteId, range],
    queryFn: () => getPaceCurve(athleteId, range),
    enabled: enabled && athleteId !== "",
  });
}
