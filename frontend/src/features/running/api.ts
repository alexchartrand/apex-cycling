import { apiFetch } from "../../api/client";
import type { BestEffortPoint, RunningProfile } from "../activities/types";

const base = (athleteId: string) => `/athletes/${athleteId}`;

export function getRunningProfile(athleteId: string, days: number): Promise<RunningProfile> {
  return apiFetch<RunningProfile>(`${base(athleteId)}/running-profile?days=${days}`);
}

export function getPaceCurve(athleteId: string, range: { start?: string; end?: string } = {}): Promise<BestEffortPoint[]> {
  const query = new URLSearchParams();
  if (range.start) query.set("start", range.start);
  if (range.end) query.set("end", range.end);
  const suffix = query.size > 0 ? `?${query.toString()}` : "";
  return apiFetch<BestEffortPoint[]>(`${base(athleteId)}/pace-curve${suffix}`);
}
