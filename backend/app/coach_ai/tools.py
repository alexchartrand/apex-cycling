"""The functions the model may call during a conversation.

All are reads through the existing services (as `AI_VIEWER`, so no Strava
data), except `save_profile`, which stores intake answers and the athlete's
lasting preferences, `save_plan_notes`, which stores what they asked for one
plan, and `propose_changes`, which stores a *proposal* — nothing reaches the calendar
until the athlete accepts it.
"""

import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.fusion_service import add_activity_metrics_to_efforts
from app.athletes.lifts import LiftWrite, record_lift
from app.athletes.models import Athlete
from app.coach_ai import context
from app.coach_ai.models import AiCoachProfile, AiProposal, ProposalKind, ProposalStatus
from app.coach_ai.proposals import athlete_user, create_proposal
from app.coach_ai.schemas import PROFILE_FIELDS, CoachProfile
from app.db.base import utcnow
from app.training.service import get_session_efforts
from app.training_plans.models import TrainingPlan
from app.training_plans.schemas import MAX_PLAN_NOTES
from app.training_plans.service import is_locked_for_ai
from app.training_plans.strength_goals import STRENGTH_GOALS
from app.workouts.lifts import LIFT_KEYS
from app.workouts.service import get_workout, list_workouts

logger = logging.getLogger("coach_ai.tools")

MAX_RANGE_DAYS = 120


def _fn(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required or []},
        },
    }


_DATE = {"type": "string", "description": "YYYY-MM-DD"}

READ_TOOLS = [
    _fn(
        "get_plans",
        "Planned sessions between two dates (inclusive), with plan_id, status (planned/done/skipped), "
        "author (athlete/coach/ai; 'locked' = the coach's, never change it), minutes and TSS. "
        "with_steps=true adds each workout's step tree.",
        {"start": _DATE, "end": _DATE, "with_steps": {"type": "boolean"}},
        ["start", "end"],
    ),
    _fn(
        "get_training",
        "What was actually done between two dates: rides/gym recordings (minutes, TSS, NP, HR, RPE, notes) "
        "and track sessions (session_id, RPE, notes).",
        {"start": _DATE, "end": _DATE},
        ["start", "end"],
    ),
    _fn(
        "get_session_efforts",
        "The efforts of one track session (by session_id from get_training): laps, times, start type, pacing, "
        "average power/HR when a recording is linked.",
        {"session_id": {"type": "string"}},
        ["session_id"],
    ),
    _fn(
        "get_training_load",
        "Weekly TSS and the current CTL (fitness), ATL (fatigue), TSB (form) over the last N weeks.",
        {"weeks": {"type": "integer", "minimum": 1, "maximum": 26}},
        ["weeks"],
    ),
    _fn(
        "get_power_profile",
        "Best power at standard durations, critical power and W′ over the last N days.",
        {"days": {"type": "integer", "minimum": 14, "maximum": 365}},
        ["days"],
    ),
    _fn(
        "get_running_profile",
        "Best run times per distance (400 m to marathon), critical speed, a threshold-pace suggestion and "
        "predicted race times over the last N days (runs only).",
        {"days": {"type": "integer", "minimum": 14, "maximum": 365}},
        ["days"],
    ),
    _fn(
        "list_workouts",
        "The athlete's workout library and the built-in presets: id, name, sport (cycling/running/strength), tags, "
        "minutes, TSS, track or not. Optional text search and sport filter. References and ideas: you normally "
        "write each session's workout yourself.",
        {"search": {"type": "string"}, "sport": {"type": "string", "enum": ["cycling", "running", "strength"]}},
    ),
    _fn("get_workout", "One library workout or preset with its step tree.", {"workout_id": {"type": "string"}}, ["workout_id"]),
]

PROFILE_TOOL = _fn(
    "save_profile",
    "Store what the athlete told you about themself (only the fields you learnt). A plan's goal, dates and "
    "weekly hours are not stored here: they go in propose_changes' plan. Fields: available_days and track_days "
    "(ISO weekdays 1=Mon…7=Sun), max_weekday_minutes, max_weekend_minutes, experience (text), "
    "injuries (text, 'none' if none), gym (bool), gym_details (equipment, lifting experience), "
    "lifts (list, stored as dated 1RMs: {\"lift\": key, \"one_rm_kg\"} for a known 1RM, or {\"lift\", \"kg\", \"reps\" (≤ 10), "
    "\"rir\"?} for a recent set, from which the 1RM is estimated; keys: " + ", ".join(LIFT_KEYS) + "), indoor_trainer (bool), "
    "power_meter (bool), running_km_per_week, longest_run_km, treadmill (bool), heart_rate_monitor (bool), "
    "other (text), preferences_add and preferences_remove (lists of short texts: the athlete's lasting likes, "
    "dislikes and constraints across every plan, e.g. \"no Bulgarian split squats (knee)\"; the brief's "
    "intake.preferences lists them, remove an entry by its exact text).",
    {"fields": {"type": "object"}},
    ["fields"],
)

PLAN_NOTES_TOOL = _fn(
    "save_plan_notes",
    "Replace the standing notes of one training plan (the brief's training_plans[].notes): what the athlete "
    "asked for this plan only (\"no runs on Mondays\", \"no box jumps this block\"). Send the whole text, "
    "keeping what still applies; an empty text clears them. Not for the coach's plans (locked).",
    {"training_plan_id": {"type": "string"}, "notes": {"type": "string"}},
    ["training_plan_id", "notes"],
)

PROPOSE_TOOL = _fn(
    "propose_changes",
    "Propose changes to the calendar. Nothing changes until the athlete accepts. ops is a list of "
    '{"op":"create","date","title","description"?, and either "workout": '
    '{"name","description"?,"sport"?:"cycling"|"running"|"strength","steps":[…],"save_to_library"?} (the usual way) '
    'or "workout_id" (a library workout the athlete or their coach asked for)} | {"op":"update","plan_id", any of date/title/'
    'description/workout_id/workout} | {"op":"skip","plan_id","reason"?} | {"op":"delete","plan_id","reason"?}. '
    "Every session belongs to a training plan. For a new plan give plan = "
    '{"name","sport":"cycling"|"track_cycling"|"running","start_date"?,"end_date"?,"goal_text"?,"goal_date"?,'
    '"hours_per_week"?,"notes"? (what the athlete asked for this plan only),"strength_goals"?:[up to 3 of ' + ", ".join(STRENGTH_GOALS) + ' by priority],"phases"?:[{"kind":"base"|"build"|"peak"|"taper"|"race"|"recovery"|"transition",'
    '"start","end","focus"?,"hours"?}]}; to work on an existing plan give training_plan_id instead '
    "(the brief's training_plans; a plan with by=coach can't be changed), with strength_goals (same keys) when the "
    "gym goals agreed with the athlete differ from the plan's. A create op may name another plan "
    "with its own training_plan_id. "
    "For a new program also give goal, race and outline (one entry per week from the program's first week, the detailed ones included, up to and including the race week: "
    '[{"week_start":"YYYY-MM-DD (a Monday)","focus","hours"?,"notes"?}]). '
    'race = {"name","date","priority":"A"|"B"|"C","location"?,"event_key"?,"start_type"?,"target_time_ms"?}: '
    "on Accept it goes on the athlete's season calendar (taper countdown) and, with event, start and time "
    "(a running race: event_key run_5k/run_10k/run_half/run_marathon…, no start), becomes their goal. Give it when the program aims at a race the brief doesn't list yet. "
    "The answer lists errors to fix (then call again) or the proposal id.",
    {
        "summary": {"type": "string", "description": "What changes and why, 1-4 sentences, athlete's language"},
        "ops": {"type": "array", "items": {"type": "object"}},
        "plan": {"type": "object"},
        "training_plan_id": {"type": "string"},
        "strength_goals": {"type": "array", "items": {"type": "string"}},
        "goal": {"type": "string"},
        "race": {"type": "object"},
        "outline": {"type": "array", "items": {"type": "object"}},
    },
    ["summary", "ops"],
)


@dataclass
class ToolContext:
    db: AsyncSession
    athlete: Athlete
    conversation_id: uuid.UUID
    proposal_kind: ProposalKind
    # The plan the conversation is about: proposals work on it unless they say otherwise.
    training_plan_id: uuid.UUID | None = None
    allow_profile: bool = True
    allow_proposals: bool = True
    proposals: list[AiProposal] = field(default_factory=list)


def tools_for(ctx: ToolContext) -> list[dict]:
    tools = list(READ_TOOLS)
    if ctx.allow_profile:
        tools.extend([PROFILE_TOOL, PLAN_NOTES_TOOL])
    if ctx.allow_proposals:
        tools.append(PROPOSE_TOOL)
    return tools


class ToolArgumentError(Exception):
    pass


def _date(args: dict, key: str) -> date:
    try:
        return date.fromisoformat(str(args[key]))
    except (KeyError, ValueError) as exc:
        raise ToolArgumentError(f"{key} must be a date YYYY-MM-DD") from exc


def _range(args: dict) -> tuple[date, date]:
    start, end = _date(args, "start"), _date(args, "end")
    if end < start:
        start, end = end, start
    if (end - start).days > MAX_RANGE_DAYS:
        raise ToolArgumentError(f"at most {MAX_RANGE_DAYS} days at a time")
    return start, end


def _int(args: dict, key: str, low: int, high: int, default: int) -> int:
    try:
        return max(low, min(high, int(args.get(key, default))))
    except (TypeError, ValueError):
        return default


async def _efforts(ctx: ToolContext, args: dict) -> object:
    session_id = str(args.get("session_id", ""))
    efforts = await get_session_efforts(ctx.db, ctx.athlete.id, session_id)
    if efforts is None:
        return {"error": "no such session"}
    await add_activity_metrics_to_efforts(ctx.db, ctx.athlete, context.ai_viewer(), session_id, efforts)
    out = []
    for effort in efforts:
        out.append(
            {
                "index": effort.index,
                "track": effort.track_name,
                "label": effort.label,
                "start": effort.start_type.value,
                "laps": effort.completed_lap_count,
                "distance_m": effort.distance_m,
                "total": context.ms_text(effort.total_time_ms),
                "best_lap": context.ms_text(effort.best_lap_ms),
                "lap_times": [context.ms_text(t) for t in effort.lap_times_ms],
                "avg_kmh": effort.avg_speed_kmh,
                "pacing_cv_pct": effort.pacing.cv_pct if effort.pacing else None,
                "fade_pct": effort.pacing.fade_pct if effort.pacing else None,
                "avg_power_w": effort.avg_power_w,
                "avg_hr": effort.avg_heart_rate,
                "avg_cadence": effort.avg_cadence,
            }
        )
    return out


async def _workouts(ctx: ToolContext, args: dict) -> object:
    user = await athlete_user(ctx.db, ctx.athlete)
    search = str(args.get("search") or "").strip() or None
    sport = args.get("sport") if args.get("sport") in ("cycling", "running") else None
    rows = await list_workouts(ctx.db, user, query=search, sport=sport)
    return [
        {
            "workout_id": str(w.id),
            "name": w.name,
            "sport": w.sport,
            "source": w.source.value,
            "tags": w.tags,
            "minutes": round(w.duration_s / 60),
            "tss": round(w.tss) if w.tss is not None else None,
            "track": w.is_track,
        }
        for w in rows[:80]
    ]


async def _workout(ctx: ToolContext, args: dict) -> object:
    try:
        workout_id = uuid.UUID(str(args.get("workout_id")))
    except ValueError:
        return {"error": "workout_id is not an id"}
    read = await get_workout(ctx.db, await athlete_user(ctx.db, ctx.athlete), workout_id)
    if read is None:
        return {"error": "no such workout"}
    return {
        "workout_id": str(read.id),
        "name": read.name,
        "description": read.description,
        "sport": read.sport,
        "minutes": round(read.duration_s / 60),
        "tss": round(read.tss) if read.tss is not None else None,
        "steps": [item.model_dump(mode="json", exclude_none=True) for item in read.steps],
    }


async def _save_profile(ctx: ToolContext, args: dict) -> object:
    fields = args.get("fields")
    if not isinstance(fields, dict):
        return {"error": "fields must be an object"}
    fields = dict(fields)
    if "preferences" in fields:
        return {"error": "use preferences_add and preferences_remove, not preferences"}
    adding = _texts(fields.pop("preferences_add", None))
    removing = _texts(fields.pop("preferences_remove", None))
    if adding is None or removing is None:
        return {"error": "preferences_add and preferences_remove are lists of texts"}
    lifts = fields.pop("lifts", None)
    saved_lifts = await _save_lifts(ctx, lifts) if lifts is not None else None
    if isinstance(saved_lifts, dict) and "error" in saved_lifts:
        return saved_lifts
    if not fields and not adding and not removing:
        return {"saved": ["lifts"] if lifts is not None else [], "lifts": saved_lifts}
    unknown = sorted(set(fields) - set(PROFILE_FIELDS))
    row = await ctx.db.scalar(select(AiCoachProfile).where(AiCoachProfile.athlete_id == ctx.athlete.id))
    if row is None:
        row = AiCoachProfile(athlete_id=ctx.athlete.id, answers={})
        ctx.db.add(row)
    merged = {**(row.answers or {}), **{k: v for k, v in fields.items() if k in PROFILE_FIELDS}}
    preferences, not_found = _edit_preferences(list(merged.get("preferences") or []), adding, removing)
    merged["preferences"] = preferences
    try:
        profile = CoachProfile.model_validate(merged)
    except ValidationError as exc:
        return {"error": [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]}
    row.answers = profile.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
    row.updated_at = utcnow()
    await ctx.db.flush()
    saved = sorted(set(fields) - set(unknown))
    if adding or len(removing) > len(not_found):
        saved.append("preferences")
    answer: dict = {"saved": saved, "ignored": unknown, "profile": row.answers}
    if not_found:
        answer["preferences_not_found"] = not_found
    if saved_lifts is not None:
        answer["saved"].append("lifts")
        answer["lifts"] = saved_lifts
    return answer


def _texts(value: object) -> list[str] | None:
    """A list of non-blank texts (a lone string counts as one); None when it isn't one."""
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        return None
    return [" ".join(v.split()) for v in value if v.strip()]


def _edit_preferences(current: list[str], adding: list[str], removing: list[str]) -> tuple[list[str], list[str]]:
    """Removes by text (case and spacing ignored), then appends; returns the
    list and the removals that matched nothing."""

    def key(text: str) -> str:
        return " ".join(text.split()).casefold()

    wanted_gone = {key(t): t for t in removing}
    kept = [p for p in current if key(p) not in wanted_gone]
    found = {key(p) for p in current}
    not_found = [t for k, t in wanted_gone.items() if k not in found]
    return kept + adding, not_found


async def _save_plan_notes(ctx: ToolContext, args: dict) -> object:
    try:
        plan_id = uuid.UUID(str(args.get("training_plan_id", "")))
    except ValueError:
        return {"error": "training_plan_id must be a plan id from the brief's training_plans"}
    notes = args.get("notes")
    if not isinstance(notes, str):
        return {"error": "notes must be a text"}
    notes = notes.strip() or None
    if notes is not None and len(notes) > MAX_PLAN_NOTES:
        return {"error": f"notes are at most {MAX_PLAN_NOTES} characters; keep only what still applies"}
    plan = await ctx.db.get(TrainingPlan, plan_id)
    if plan is None or plan.athlete_id != ctx.athlete.id:
        return {"error": f"no training plan {plan_id}"}
    if is_locked_for_ai(plan, ctx.athlete):
        return {"error": f"“{plan.name}” is the coach's plan and can't be changed; suggest the athlete tells their coach"}
    plan.notes = notes
    await ctx.db.flush()
    return {"saved": True, "training_plan_id": str(plan.id), "notes": plan.notes}


async def _save_lifts(ctx: ToolContext, lifts: object) -> object:
    """[{lift, one_rm_kg}] (a 1RM the athlete told) or [{lift, kg, reps, rir?}]
    (a recent set, from which the 1RM is estimated), dated today."""
    if not isinstance(lifts, list):
        return {"error": "lifts must be a list"}
    today = await context.today_of(ctx.db, ctx.athlete)
    payloads = []
    for i, entry in enumerate(lifts):
        if not isinstance(entry, dict):
            return {"error": f"lifts[{i}] must be an object"}
        raw = {"lift_key": entry.get("lift"), "effective_date": today}
        if entry.get("one_rm_kg") is not None:
            raw |= {"one_rm_kg": entry["one_rm_kg"], "source": "reported"}
        else:
            raw |= {"set_kg": entry.get("kg"), "set_reps": entry.get("reps"), "set_rir": entry.get("rir")}
        try:
            payloads.append(LiftWrite.model_validate(raw))
        except ValidationError as exc:
            return {"error": [f"lifts[{i}]: {e['msg']}" for e in exc.errors()]}
    out = {}
    for payload in payloads:
        row = await record_lift(ctx.db, ctx.athlete.id, payload)
        out[row.lift_key] = {"one_rm_kg": round(row.one_rm_kg, 1), "source": row.source}
    return out


async def _propose(ctx: ToolContext, args: dict) -> object:
    raw = {
        key: args[key]
        for key in ("ops", "plan", "training_plan_id", "goal", "race", "outline")
        if args.get(key) not in (None, "", [], {})
    }
    if isinstance(args.get("strength_goals"), list):  # [] = no gym goals any more
        if isinstance(raw.get("plan"), dict):  # a new plan carries its own
            raw["plan"] = {"strength_goals": args["strength_goals"], **raw["plan"]}
        else:
            raw["strength_goals"] = args["strength_goals"]
    if ctx.training_plan_id is not None and "plan" not in raw:
        raw.setdefault("training_plan_id", str(ctx.training_plan_id))
    proposal, checked, errors = await create_proposal(
        ctx.db,
        ctx.athlete,
        kind=ctx.proposal_kind,
        summary=str(args.get("summary") or ""),
        raw_payload=raw,
        conversation_id=ctx.conversation_id,
    )
    if proposal is None:
        return {"ok": False, "errors": errors}
    # A proposal made earlier in this turn and now replaced gets no card.
    ctx.proposals = [p for p in ctx.proposals if p.status == ProposalStatus.PENDING.value]
    ctx.proposals.append(proposal)
    answer: dict = {
        "ok": True,
        "proposal_id": str(proposal.id),
        "note": "Shown to the athlete as a card with Accept / Reject. Don't repeat its content in detail.",
    }
    warnings = list(checked.warnings) + [
        f"ops[{index}] {item.planned_date} “{item.title}”: {warning}"
        for index, item in enumerate(checked.items)
        for warning in item.warnings
    ]
    if checked.replaced:
        answer["replaces"] = (
            f"{len(checked.replaced)} upcoming sessions you wrote for this plan before (from "
            f"{checked.replaced[0].planned_date} on) are removed on Accept; they don't count in the hours."
        )
    if warnings:
        answer["warnings"] = warnings
        answer["warnings_note"] = (
            "too_long = longer than the athlete's maximum for that day; outline_short = the program stops "
            "before its race or goal date; over_hours = a week over the hours of the plans running then; "
            "not_available_day = not a training "
            "day. Fix real problems by calling propose_changes again (the new proposal replaces this one); "
            "otherwise tell the athlete briefly why."
        )
    return answer


CUT_OFF = {
    "error": "your call was cut off at the output limit, so nothing was done. Send a shorter call: "
    "detail fewer weeks (the rest goes in outline), keep labels and notes short, and use repeats "
    "instead of writing the same steps out."
}


async def run_tool(ctx: ToolContext, name: str, arguments: str) -> str:
    """The tool's answer as JSON text (errors included, for the model to read)."""
    try:
        args = json.loads(arguments or "{}")
        if not isinstance(args, dict):
            raise ToolArgumentError("arguments must be an object")
        db, athlete = ctx.db, ctx.athlete
        if name == "get_plans":
            start, end = _range(args)
            result: object = await context.plan_lines(db, athlete, start, end, with_steps=bool(args.get("with_steps")))
        elif name == "get_training":
            start, end = _range(args)
            result = await context.recent_training(db, athlete, start, end)
        elif name == "get_session_efforts":
            result = await _efforts(ctx, args)
        elif name == "get_training_load":
            weeks = _int(args, "weeks", 1, 26, 8)
            result = await context.load_summary(db, athlete, await context.today_of(db, athlete), weeks=weeks)
        elif name == "get_power_profile":
            result = await context.power_summary(db, athlete, days=_int(args, "days", 14, 365, 150))
        elif name == "get_running_profile":
            result = await context.running_summary(db, athlete, days=_int(args, "days", 14, 365, 120)) or {
                "note": "no runs in that window"
            }
        elif name == "list_workouts":
            result = await _workouts(ctx, args)
        elif name == "get_workout":
            result = await _workout(ctx, args)
        elif name == "save_profile" and ctx.allow_profile:
            result = await _save_profile(ctx, args)
        elif name == "save_plan_notes" and ctx.allow_profile:
            result = await _save_plan_notes(ctx, args)
        elif name == "propose_changes" and ctx.allow_proposals:
            result = await _propose(ctx, args)
        else:
            result = {"error": f"unknown tool {name}"}
    except json.JSONDecodeError:
        result = {"error": "arguments are not valid JSON"}
    except ToolArgumentError as exc:
        result = {"error": str(exc)}
    except Exception:  # a tool bug must not end the conversation
        logger.exception("AI coach tool %s failed", name)
        result = {"error": "the tool failed"}
    return context.to_json(result)


def default_range(today: date) -> tuple[date, date]:
    return today - timedelta(days=14), today + timedelta(days=28)
