import {
  Activity as ActivityIcon,
  Bike,
  Droplets,
  Dumbbell,
  Footprints,
  Gauge,
  HandGrab,
  House,
  Mountain,
  MountainSnow,
  Sailboat,
  Snowflake,
  TreePine,
  type LucideIcon,
} from "lucide-react";
import type { LogItem } from "./logItems";
import type { Channel } from "./streamChart";
import type { Activity, ActivityType, ActivityUpdate } from "./types";

/** Every kind of training, in the order pickers and legends show them. */
export const ACTIVITY_TYPES: readonly ActivityType[] = [
  "track_cycling",
  "cycling",
  "indoor_cycling",
  "running",
  "trail_running",
  "treadmill",
  "strength",
  "swimming",
  "hiking",
  "skiing",
  "rowing",
  "climbing",
  "mountaineering",
  "other",
];

/** The type's color, a theme token (`--color-type-*` in tokens.css). */
export function typeColor(type: ActivityType): string {
  return `var(--color-type-${type})`;
}

const ICONS: Record<ActivityType, LucideIcon> = {
  cycling: Bike,
  track_cycling: Gauge,
  indoor_cycling: House,
  running: Footprints,
  trail_running: Mountain,
  treadmill: House,
  strength: Dumbbell,
  swimming: Droplets,
  hiking: TreePine,
  skiing: Snowflake,
  rowing: Sailboat,
  climbing: HandGrab,
  mountaineering: MountainSnow,
  other: ActivityIcon,
};

/** What a recording of each type shows: the chart's channels and the analyses that make sense for it. */
export interface TypeFeatures {
  /** Stream channels charted (when the recording has them), in order. */
  channels: readonly Channel[];
  /** Distance may be the chart's x axis (not in the gym). */
  distanceAxis: boolean;
  /** Power zones and the ride's own power curve. */
  power: boolean;
  /** A gear can be set on the ride, for the cadence it implies at the recorded speed (fixed gear). */
  gearing: boolean;
  /** Elevation gain is worth a stat tile. */
  elevation: boolean;
  /** Running: pace instead of speed, cadence in steps/min, pace zones and best efforts. */
  running: boolean;
  /** Grade-adjusted pace is worth a tile (not on a treadmill, which has no grade). */
  gap: boolean;
}

const ALL_CHANNELS: readonly Channel[] = ["power", "heartRate", "cadence", "speed", "altitude"];
const RUN_DYNAMICS: readonly Channel[] = ["strideLength", "verticalOscillation", "groundContact", "verticalRatio"];
const NO_RUN = { running: false, gap: false } as const;

export const TYPE_FEATURES: Record<ActivityType, TypeFeatures> = {
  cycling: { channels: ALL_CHANNELS, distanceAxis: true, power: true, gearing: false, elevation: true, ...NO_RUN },
  track_cycling: {
    channels: ["power", "heartRate", "cadence", "speed"],
    distanceAxis: true,
    power: true,
    gearing: true,
    elevation: false,
    ...NO_RUN,
  },
  // Zwift and the like simulate a real road, altitude and distance included.
  indoor_cycling: { channels: ALL_CHANNELS, distanceAxis: true, power: true, gearing: false, elevation: true, ...NO_RUN },
  // A run's power (Stryd, a watch) is charted but never analysed as cycling power.
  running: {
    channels: ["pace", "heartRate", "cadence", "power", "altitude", ...RUN_DYNAMICS],
    distanceAxis: true,
    power: false,
    gearing: false,
    elevation: true,
    running: true,
    gap: true,
  },
  trail_running: {
    channels: ["pace", "heartRate", "cadence", "power", "altitude", ...RUN_DYNAMICS],
    distanceAxis: true,
    power: false,
    gearing: false,
    elevation: true,
    running: true,
    gap: true,
  },
  // A treadmill's "altitude" is a constant or an incline setting, not a climb.
  treadmill: {
    channels: ["pace", "heartRate", "cadence", "power", ...RUN_DYNAMICS],
    distanceAxis: true,
    power: false,
    gearing: false,
    elevation: false,
    running: true,
    gap: false,
  },
  strength: { channels: ["heartRate"], distanceAxis: false, power: false, gearing: false, elevation: false, ...NO_RUN },
  // The other sports: their power (a rowing machine, a ski erg) is charted, never analysed as cycling power.
  swimming: { channels: ["heartRate", "speed"], distanceAxis: true, power: false, gearing: false, elevation: false, ...NO_RUN },
  hiking: { channels: ["heartRate", "speed", "altitude"], distanceAxis: true, power: false, gearing: false, elevation: true, ...NO_RUN },
  skiing: { channels: ["heartRate", "speed", "altitude"], distanceAxis: true, power: false, gearing: false, elevation: true, ...NO_RUN },
  rowing: {
    channels: ["heartRate", "power", "cadence", "speed"],
    distanceAxis: true,
    power: false,
    gearing: false,
    elevation: false,
    ...NO_RUN,
  },
  climbing: { channels: ["heartRate"], distanceAxis: false, power: false, gearing: false, elevation: false, ...NO_RUN },
  mountaineering: {
    channels: ["heartRate", "speed", "altitude"],
    distanceAxis: true,
    power: false,
    gearing: false,
    elevation: true,
    ...NO_RUN,
  },
  other: { channels: ALL_CHANNELS, distanceAxis: true, power: true, gearing: false, elevation: true, ...NO_RUN },
};

export function typeFeatures(type: ActivityType): TypeFeatures {
  return TYPE_FEATURES[type] ?? TYPE_FEATURES.other; // a type newer than this build
}

/** Only a track ride can be linked to a sqorz session (the backend refuses the rest). */
export function linksToSession(type: ActivityType): boolean {
  return type === "track_cycling";
}

export function typeIcon(type: ActivityType): LucideIcon {
  return ICONS[type] ?? ActivityIcon; // a type newer than this build
}

/** A sqorz session is track cycling; an activity is what it says. */
export function typeOfLogItem(item: LogItem): ActivityType {
  return item.kind === "session" ? "track_cycling" : item.activity.activity_type;
}

export function isActivityType(value: string): value is ActivityType {
  return (ACTIVITY_TYPES as readonly string[]).includes(value);
}

/** `?types=cycling,strength` → the types shown; null (absent or nothing valid) = all of them. */
export function parseTypeFilter(param: string | null): Set<ActivityType> | null {
  if (!param) return null;
  const types = param.split(",").filter(isActivityType);
  return types.length ? new Set(types) : null;
}

/** The query value for a set of selected types; null when none is selected (no filter). */
export function typeFilterParam(types: Set<ActivityType> | null): string | null {
  if (!types || types.size === 0) return null;
  return ACTIVITY_TYPES.filter((type) => types.has(type)).join(",");
}

/** Toggles one type in the filter: from no filter it shows only that type; deselecting the last one clears the filter (null = everything). */
export function toggleType(selected: Set<ActivityType> | null, type: ActivityType): Set<ActivityType> | null {
  const next = new Set(selected ?? []);
  if (next.has(type)) next.delete(type);
  else next.add(type);
  return next.size === 0 ? null : next;
}

/** The type picker's "follow the source" choice. */
export const AUTO_TYPE = "auto";

/** What the name/type dialog changes on the activity (empty when its fields match it). */
export function identityChanges(activity: Activity, name: string, type: string): ActivityUpdate {
  const changes: ActivityUpdate = {};
  if (name.trim() !== (activity.name ?? "")) changes.name = name.trim() || null;
  const current = activity.activity_type_manual ? activity.activity_type : AUTO_TYPE;
  if (type !== current) changes.activity_type = isActivityType(type) ? type : null;
  return changes;
}

export function filterLogItems(items: LogItem[], shown: Set<ActivityType> | null): LogItem[] {
  return shown ? items.filter((item) => shown.has(typeOfLogItem(item))) : items;
}
