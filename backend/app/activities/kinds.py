"""What kind of training an activity is.

Sources name it in their own vocabularies (FIT `sport`/`sub_sport`, TCX
`Sport`, GPX `<type>`, Intervals.icu and Strava activity types) and are often
wrong — a trainer ride arrives as plain "cycling" — so `classify` gives the
best guess and the athlete may override it (`Activity.activity_type_manual`).

Stored as a plain string column (not a database enum) so a new kind is just a
new member here. Power analysis only ever reads `CYCLING_TYPES`, so the power
of a run (Stryd, a Garmin watch) can't leak into the cycling power curve.

Names are read in two steps: the *family* first (running or not: "road" and
"virtual_activity" are FIT sub-sports of both cycling and running), then the
most specific kind within it.
"""

import enum
import re


class ActivityType(str, enum.Enum):
    CYCLING = "cycling"
    TRACK_CYCLING = "track_cycling"
    INDOOR_CYCLING = "indoor_cycling"
    RUNNING = "running"
    TRAIL_RUNNING = "trail_running"
    TREADMILL = "treadmill"
    STRENGTH = "strength"
    SWIMMING = "swimming"
    HIKING = "hiking"
    SKIING = "skiing"
    ROWING = "rowing"
    CLIMBING = "climbing"
    MOUNTAINEERING = "mountaineering"
    OTHER = "other"


CYCLING_TYPES: frozenset[ActivityType] = frozenset(
    {ActivityType.CYCLING, ActivityType.TRACK_CYCLING, ActivityType.INDOOR_CYCLING}
)
CYCLING_TYPE_VALUES: tuple[str, ...] = tuple(sorted(t.value for t in CYCLING_TYPES))

RUNNING_TYPES: frozenset[ActivityType] = frozenset(
    {ActivityType.RUNNING, ActivityType.TRAIL_RUNNING, ActivityType.TREADMILL}
)
RUNNING_TYPE_VALUES: tuple[str, ...] = tuple(sorted(t.value for t in RUNNING_TYPES))

# The sports an athlete says they do (`Athlete.sports`): what the app shows them.
# Coarser than activity types — indoor rides are "cycling", treadmill runs "running".
ATHLETE_SPORTS: tuple[str, ...] = (
    ActivityType.TRACK_CYCLING.value,
    ActivityType.CYCLING.value,
    ActivityType.RUNNING.value,
    ActivityType.STRENGTH.value,
)

# The sports a training plan can be for (`training_plans`).
PLAN_SPORTS: tuple[str, ...] = (ActivityType.CYCLING.value, ActivityType.TRACK_CYCLING.value, ActivityType.RUNNING.value)


def is_running(activity_type: str | None) -> bool:
    return activity_type in RUNNING_TYPE_VALUES

# Normalized (lower case, letters only) source names → kind.
_NAMES: dict[str, ActivityType] = {
    # FIT sport / sub_sport (fitdecode's names), TCX, GPX
    "cycling": ActivityType.CYCLING,
    "biking": ActivityType.CYCLING,
    "bike": ActivityType.CYCLING,
    "road": ActivityType.CYCLING,
    "mountain": ActivityType.CYCLING,
    "gravelcycling": ActivityType.CYCLING,
    "cyclocross": ActivityType.CYCLING,
    "ebiking": ActivityType.CYCLING,
    "trackcycling": ActivityType.TRACK_CYCLING,
    "indoorcycling": ActivityType.INDOOR_CYCLING,
    "virtualactivity": ActivityType.INDOOR_CYCLING,
    "spin": ActivityType.INDOOR_CYCLING,
    "training": ActivityType.STRENGTH,
    "strengthtraining": ActivityType.STRENGTH,
    "fitnessequipment": ActivityType.STRENGTH,
    # Intervals.icu / Strava activity types
    "ride": ActivityType.CYCLING,
    "gravelride": ActivityType.CYCLING,
    "mountainbikeride": ActivityType.CYCLING,
    "ebikeride": ActivityType.CYCLING,
    "emountainbikeride": ActivityType.CYCLING,
    "velomobile": ActivityType.CYCLING,
    "handcycle": ActivityType.CYCLING,
    "trackride": ActivityType.TRACK_CYCLING,
    "virtualride": ActivityType.INDOOR_CYCLING,
    "weighttraining": ActivityType.STRENGTH,
    "crossfit": ActivityType.STRENGTH,
    "workout": ActivityType.STRENGTH,
    # The other sports: FIT sport / sub_sport names first, then Intervals.icu / Strava types.
    "swimming": ActivityType.SWIMMING,
    "lapswimming": ActivityType.SWIMMING,
    "openwater": ActivityType.SWIMMING,
    "swim": ActivityType.SWIMMING,
    "openwaterswim": ActivityType.SWIMMING,
    "walking": ActivityType.HIKING,
    "hiking": ActivityType.HIKING,
    "walk": ActivityType.HIKING,
    "hike": ActivityType.HIKING,
    "snowshoe": ActivityType.HIKING,
    "snowshoeing": ActivityType.HIKING,
    "crosscountryskiing": ActivityType.SKIING,
    "alpineskiing": ActivityType.SKIING,
    "backcountryskiing": ActivityType.SKIING,
    "nordicski": ActivityType.SKIING,
    "alpineski": ActivityType.SKIING,
    "backcountryski": ActivityType.SKIING,
    "rollerski": ActivityType.SKIING,
    "rowing": ActivityType.ROWING,
    "indoorrowing": ActivityType.ROWING,
    "paddling": ActivityType.ROWING,
    "kayaking": ActivityType.ROWING,
    "virtualrow": ActivityType.ROWING,
    "canoeing": ActivityType.ROWING,
    "rockclimbing": ActivityType.CLIMBING,
    "bouldering": ActivityType.CLIMBING,
    "indoorclimbing": ActivityType.CLIMBING,
    "climbing": ActivityType.CLIMBING,
    "mountaineering": ActivityType.MOUNTAINEERING,
}

# Names that make an activity a run. Within a run, the sub-sport picks the kind
# (`_RUNNING_SUBSPORTS`); anything else there is a plain run.
_RUNNING_NAMES: dict[str, ActivityType] = {
    # FIT sport / sub_sport, TCX "Running", GPX <type>
    "running": ActivityType.RUNNING,
    "run": ActivityType.RUNNING,
    "trailrunning": ActivityType.TRAIL_RUNNING,
    "indoorrunning": ActivityType.TREADMILL,
    "treadmillrunning": ActivityType.TREADMILL,
    # Intervals.icu / Strava
    "trailrun": ActivityType.TRAIL_RUNNING,
    "virtualrun": ActivityType.TREADMILL,
    "treadmill": ActivityType.TREADMILL,
}
_RUNNING_SUBSPORTS: dict[str, ActivityType] = {
    "trail": ActivityType.TRAIL_RUNNING,
    "virtualactivity": ActivityType.TREADMILL,
    "treadmill": ActivityType.TREADMILL,
    "indoor": ActivityType.TREADMILL,
}

# A specific answer beats a vague one: "cycling" + "indoor_cycling" is indoor.
_SPECIFICITY = {
    ActivityType.OTHER: 0,
    ActivityType.CYCLING: 1,
    ActivityType.STRENGTH: 2,
    ActivityType.TRACK_CYCLING: 3,
    ActivityType.INDOOR_CYCLING: 3,
    ActivityType.RUNNING: 1,
    ActivityType.TRAIL_RUNNING: 3,
    ActivityType.TREADMILL: 3,
    # Above strength, so a rowing machine (FIT "fitness_equipment" + "indoor_rowing") is rowing.
    ActivityType.SWIMMING: 3,
    ActivityType.HIKING: 3,
    ActivityType.SKIING: 3,
    ActivityType.ROWING: 3,
    ActivityType.CLIMBING: 3,
    ActivityType.MOUNTAINEERING: 3,
}


def detected_type(activity) -> ActivityType:
    """What the activity is when the athlete hasn't said: track cycling when
    it is linked to a sqorz session (those are velodrome laps), else the
    source's sport."""
    if activity.training_event_id is not None:
        return ActivityType.TRACK_CYCLING
    return classify(activity.sport)


def may_link_session(activity) -> bool:
    """Only a track ride can be linked to a sqorz session by hand."""
    return activity.activity_type == ActivityType.TRACK_CYCLING.value


def may_auto_link_session(activity) -> bool:
    """Auto-linking also takes a ride whose type the athlete didn't choose
    (head units mostly record the track as plain cycling): the link makes it
    track cycling. A type chosen by hand is never overridden."""
    if activity.activity_type_manual:
        return may_link_session(activity)
    return activity.activity_type in CYCLING_TYPE_VALUES


def refresh_type(activity) -> None:
    """Re-derives the type unless the athlete chose it."""
    if not activity.activity_type_manual:
        activity.activity_type = detected_type(activity).value


def _key(name: str) -> str | None:
    key = re.sub(r"[^a-z]", "", name.lower())
    return None if key in ("generic", "all", "invalid", "") else key


def _kind_of(key: str) -> ActivityType:
    return _NAMES.get(key, ActivityType.OTHER)


def _running_kind_of(key: str) -> ActivityType | None:
    """A kind of run, or None for a name that says nothing about it ("road",
    "street"…, the FIT sub-sports a run shares with a ride)."""
    return _RUNNING_NAMES.get(key) or _RUNNING_SUBSPORTS.get(key)


def source_sport(*names: str | None) -> str | None:
    """The source's names for the sport (FIT sport and sub-sport, the
    platform's type…) as the one raw `Activity.sport` string, "cycling/indoor_cycling",
    so `classify` can be re-run from the stored row alone."""
    seen: list[str] = []
    for name in names:
        name = (name or "").strip()
        if name and name.lower() not in ("generic", "none") and name.lower() not in (s.lower() for s in seen):
            seen.append(name)
    return "/".join(seen)[:64] or None


def classify(*names: str | None) -> ActivityType:
    """The most specific kind any of the source's names gives (sport,
    sub-sport, the platform's own type…, each possibly "a/b" as `source_sport`
    joins them); cycling when none is stated, since that is what this app was
    first for. Any running name makes it a run, whose sub-sport then decides
    between road, trail and treadmill."""
    keys = [key for name in names if name for part in name.split("/") if (key := _key(part))]
    if not keys:
        return ActivityType.CYCLING
    if any(key in _RUNNING_NAMES for key in keys):
        kinds = [kind for kind in map(_running_kind_of, keys) if kind is not None]
    else:
        kinds = [_kind_of(key) for key in keys]
    return max(kinds, key=lambda kind: _SPECIFICITY[kind])
