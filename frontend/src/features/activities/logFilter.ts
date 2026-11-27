import { SPORTS, SPORT_DEFS, type Sport } from "../sports/registry";
import { ACTIVITY_TYPES } from "./activityTypes";
import type { ActivityType } from "./types";

/**
 * The Log's type filter: one chip per sport the athlete does, the exact
 * types in a menu. Both write the same `?types=` set (null = everything),
 * a sport chip adding or removing all of its types at once.
 */

/** A menu group: a sport's types, or "other" for the types no sport claims. */
export type FilterGroup = { key: Sport | "other"; types: readonly ActivityType[] };

const CLAIMED = new Set<ActivityType>(SPORTS.flatMap((sport) => SPORT_DEFS[sport].activityTypes));

export const FILTER_GROUPS: readonly FilterGroup[] = [
  ...SPORTS.map((sport) => ({ key: sport, types: SPORT_DEFS[sport].activityTypes })),
  { key: "other", types: ACTIVITY_TYPES.filter((type) => !CLAIMED.has(type)) },
];

/** The sports offered as chips: the athlete's own, in settings order; none for a single sport (nothing to choose between). */
export function chipSports(sports: ReadonlySet<Sport>): Sport[] {
  const shown = SPORTS.filter((sport) => sports.has(sport));
  return shown.length > 1 ? shown : [];
}

/** Whether a sport's chip is on: every one of its types shown, some of them, or none (no filter = off). */
export function sportState(selected: ReadonlySet<ActivityType> | null, sport: Sport): "on" | "partial" | "off" {
  if (!selected) return "off";
  const types = SPORT_DEFS[sport].activityTypes;
  const count = types.filter((type) => selected.has(type)).length;
  return count === 0 ? "off" : count === types.length ? "on" : "partial";
}

/** A fully-on sport is removed; otherwise all of its types are added. Empty = no filter. */
export function toggleSport(selected: ReadonlySet<ActivityType> | null, sport: Sport): Set<ActivityType> | null {
  const next = new Set(selected ?? []);
  const types = SPORT_DEFS[sport].activityTypes;
  if (sportState(selected, sport) === "on") types.forEach((type) => next.delete(type));
  else types.forEach((type) => next.add(type));
  return next.size === 0 ? null : next;
}
