"""What a goal (or a race) can aim at: a standard track event with its start
(`training.distances.STANDARD_EVENTS`), or a running distance — `run_<key>`
for each `analysis.running.RUNNING_DISTANCES` key ("run_5k",
"run_marathon"), which has no start type. Pure.
"""

from app.analysis.running import RUNNING_DISTANCES
from app.training.distances import STANDARD_EVENTS_BY_KEY
from app.training.efforts import StartType

RUNNING_EVENT_PREFIX = "run_"
RUNNING_EVENT_KEYS: tuple[str, ...] = tuple(f"{RUNNING_EVENT_PREFIX}{key}" for key in RUNNING_DISTANCES)
# A marathon goal is hours long, a track one at most two.
MAX_TARGET_MS = 24 * 3600 * 1000


def is_running_event(event_key: str | None) -> bool:
    return event_key in RUNNING_EVENT_KEYS


def distance_key(event_key: str) -> str:
    """"run_5k" → "5k" (the best-effort key)."""
    return event_key.removeprefix(RUNNING_EVENT_PREFIX)


def running_distance_m(event_key: str) -> float:
    return RUNNING_DISTANCES[distance_key(event_key)]


def check_event(event_key: str, start_type: StartType | None, *, start_required: bool = True) -> None:
    """Raises ValueError for an unknown event, a run with a start type, or a
    track event without one (when `start_required`) or with one it lacks."""
    if is_running_event(event_key):
        if start_type is not None:
            raise ValueError("A running distance has no start type")
        return
    event = STANDARD_EVENTS_BY_KEY.get(event_key)
    if event is None:
        raise ValueError(f"Unknown event {event_key!r}")
    if start_type is None:
        if start_required:
            raise ValueError(f"{event_key} needs a start type")
        return
    if start_type not in event.start_types:
        raise ValueError(f"{event_key} has no {start_type.value} start")
