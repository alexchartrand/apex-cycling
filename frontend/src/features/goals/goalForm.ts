import { raceTime, type Formatters } from "../../i18n/format";
import { EVENT_START_TYPES, STANDARD_EVENT_KEYS, type StandardEventKey } from "../records/types";
import { parseTimeInput, timeToInput } from "../records/timeInput";
import { isRunningEvent, parseRaceTime } from "../running/distances";
import type { Goal, GoalCreate, GoalUpdate } from "./types";

export type GoalForm = {
  /** A track event, or a running distance `run_<key>`. */
  eventKey: StandardEventKey | string;
  startType: "standing" | "flying";
  time: string;
  date: string;
  /** "" = on any track. */
  trackId: string;
  /** "" = the aero test's bike. */
  bikeId: string;
  notes: string;
};

export type GoalFormErrors = { time?: true; date?: true };

const isTrackEvent = (key: string): key is StandardEventKey => (STANDARD_EVENT_KEYS as readonly string[]).includes(key);

/** A new goal: the kilo from a standing start (a runner: the 10 km), on any track, with the date left for the rider to pick. */
export function emptyGoalForm(running = false): GoalForm {
  return { eventKey: running ? "run_10k" : "1km", startType: "standing", time: "", date: "", trackId: "", bikeId: "", notes: "" };
}

export function goalFormFrom(goal: Goal, fmt: Pick<Formatters, "seconds" | "lapTime">): GoalForm {
  const running = isRunningEvent(goal.event_key);
  return {
    eventKey: running || isTrackEvent(goal.event_key) ? goal.event_key : "1km",
    startType: goal.start_type === "flying" ? "flying" : "standing",
    time: running ? raceTime(goal.target_time_ms / 1000) : timeToInput(goal.target_time_ms, fmt),
    date: goal.target_date,
    trackId: goal.track_id ?? "",
    bikeId: goal.bike_id ?? "",
    notes: goal.notes ?? "",
  };
}

/** Switching event keeps the start type when the new event has it, else falls back to its first (a run has none). */
export function withEvent(form: GoalForm, eventKey: string): GoalForm {
  if (!isTrackEvent(eventKey)) return { ...form, eventKey, trackId: "", bikeId: "" };
  const allowed = EVENT_START_TYPES[eventKey];
  return { ...form, eventKey, startType: allowed.includes(form.startType) ? form.startType : allowed[0] };
}

/** The typed target in ms: a race time ("41:40", "1:32:05") for a run, a track time otherwise. */
function targetMs(form: GoalForm): number | null {
  if (isRunningEvent(form.eventKey)) {
    const seconds = parseRaceTime(form.time);
    return seconds == null ? null : seconds * 1000;
  }
  return parseTimeInput(form.time);
}

export function goalFormErrors(form: GoalForm): GoalFormErrors {
  const errors: GoalFormErrors = {};
  if (targetMs(form) == null) errors.time = true;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(form.date)) errors.date = true;
  return errors;
}

export function goalCreatePayload(form: GoalForm): GoalCreate | null {
  const errors = goalFormErrors(form);
  if (errors.time || errors.date) return null;
  const running = isRunningEvent(form.eventKey);
  return {
    event_key: form.eventKey,
    start_type: running ? null : form.startType,
    target_time_ms: targetMs(form)!,
    target_date: form.date,
    track_id: running ? null : form.trackId || null,
    bike_id: running ? null : form.bikeId || null,
    notes: form.notes.trim() || null,
  };
}

/** What changed from the saved goal (the event and start can't change). */
export function goalUpdatePayload(form: GoalForm): GoalUpdate | null {
  const created = goalCreatePayload(form);
  if (!created) return null;
  return {
    target_time_ms: created.target_time_ms,
    target_date: created.target_date,
    track_id: created.track_id,
    bike_id: created.bike_id,
    notes: created.notes,
  };
}

/** Whole days to the target date: "in 12 days", today, or past. */
export function dueState(daysLeft: number, achieved: boolean): "reached" | "today" | "overdue" | "upcoming" {
  if (achieved) return "reached";
  if (daysLeft === 0) return "today";
  return daysLeft < 0 ? "overdue" : "upcoming";
}

/** The predicted time against the target: negative = the prediction beats it. */
export function predictedGapMs(goal: Goal): number | null {
  const predicted = goal.prediction?.time_ms ?? goal.run_prediction?.time_ms;
  return predicted != null ? predicted - goal.target_time_ms : null;
}
