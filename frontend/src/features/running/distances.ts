/**
 * The standard running distances (backend `analysis/running.py`
 * `RUNNING_DISTANCES`; never rename a key), and running goal events
 * (`run_<key>`, backend `goals/events.py`).
 */
export const RUNNING_DISTANCES = {
  "400m": 400,
  "800m": 800,
  "1k": 1000,
  "1500m": 1500,
  mile: 1609.344,
  "2k": 2000,
  "3k": 3000,
  "5k": 5000,
  "10k": 10000,
  "15k": 15000,
  half: 21097.5,
  marathon: 42195,
} as const;

export type RunningDistanceKey = keyof typeof RUNNING_DISTANCES;

export const RUNNING_DISTANCE_KEYS = Object.keys(RUNNING_DISTANCES) as RunningDistanceKey[];

/** The races offered as running goals, shortest first. */
export const RACE_KEYS: readonly RunningDistanceKey[] = ["1500m", "mile", "3k", "5k", "10k", "15k", "half", "marathon"];

export const RUNNING_EVENT_PREFIX = "run_";

export function isRunningDistanceKey(key: string): key is RunningDistanceKey {
  return key in RUNNING_DISTANCES;
}

export function isRunningEvent(eventKey: string | null | undefined): boolean {
  return eventKey != null && eventKey.startsWith(RUNNING_EVENT_PREFIX) && isRunningDistanceKey(eventKey.slice(RUNNING_EVENT_PREFIX.length));
}

/** "run_10k" → "10k"; null for a track event. */
export function distanceKeyOf(eventKey: string): RunningDistanceKey | null {
  const key = eventKey.slice(RUNNING_EVENT_PREFIX.length);
  return isRunningEvent(eventKey) && isRunningDistanceKey(key) ? key : null;
}

export function runningEvent(key: RunningDistanceKey): string {
  return `${RUNNING_EVENT_PREFIX}${key}`;
}

/** Seconds per km of a time over a distance. */
export function paceOver(distanceM: number, timeS: number): number {
  return timeS / (distanceM / 1000);
}

/**
 * A typed race time → seconds: "41:40", "1:32:05", "3:05:00"; a bare
 * number is minutes. Null when it isn't one.
 */
export function parseRaceTime(text: string): number | null {
  const parts = text.trim().split(":");
  if (parts.some((p) => !/^\d{1,3}$/.test(p))) return null;
  const numbers = parts.map(Number);
  if (numbers.length === 1) return numbers[0] > 0 ? numbers[0] * 60 : null;
  if (numbers.slice(1).some((n) => n >= 60)) return null;
  const seconds = numbers.reduce((total, n) => total * 60 + n, 0);
  return numbers.length <= 3 && seconds > 0 ? seconds : null;
}
