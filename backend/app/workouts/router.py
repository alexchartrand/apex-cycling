import uuid
from collections.abc import Awaitable

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.athletes.coaching import self_athlete
from app.auth.deps import get_current_user, require_athlete_access
from app.auth.models import User
from app.db.session import get_db
from app.workouts import export_service, service, structure
from app.workouts.export import ExportFile, ExportFormat, NeedsFtp, NeedsThresholdPace, NotForSport
from app.workouts.schemas import (
    WorkoutEstimate,
    WorkoutRead,
    WorkoutSource,
    WorkoutSteps,
    WorkoutSummary,
    WorkoutSport,
    WorkoutUpdate,
    WorkoutWrite,
)

router = APIRouter(prefix="/workouts", tags=["workouts"])

_NO_WORKOUT = HTTPException(status.HTTP_404_NOT_FOUND, "Workout not found")
_FORBIDDEN = HTTPException(status.HTTP_403_FORBIDDEN, "Only the owner changes this workout")
NEEDS_FTP = HTTPException(
    status.HTTP_409_CONFLICT, "This format needs an FTP to convert the power targets: set one in Settings"
)
NEEDS_THRESHOLD_PACE = HTTPException(
    status.HTTP_409_CONFLICT, "The pace targets need a threshold pace: set one in Settings"
)
NOT_FOR_SPORT = HTTPException(
    status.HTTP_422_UNPROCESSABLE_ENTITY, "A running or gym workout downloads as .fit only"
)


async def run_export(export: Awaitable[ExportFile | None]) -> ExportFile | None:
    """The export, its refusals as HTTP errors."""
    try:
        return await export
    except NeedsFtp:
        raise NEEDS_FTP from None
    except NeedsThresholdPace:
        raise NEEDS_THRESHOLD_PACE from None
    except NotForSport:
        raise NOT_FOR_SPORT from None


def file_response(export: ExportFile) -> Response:
    return Response(
        content=export.content,
        media_type=export.media_type,
        headers={"Content-Disposition": f'attachment; filename="{export.filename}"'},
    )


@router.get("", response_model=list[WorkoutSummary])
async def list_workouts(
    q: str | None = Query(default=None, max_length=100),
    tag: str | None = Query(default=None, max_length=30),
    track: bool | None = None,
    sport: WorkoutSport | None = None,
    source: WorkoutSource | None = None,
    min_duration_s: float | None = Query(default=None, ge=0),
    max_duration_s: float | None = Query(default=None, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WorkoutSummary]:
    """My workouts, my active coaches' libraries and the presets."""
    return await service.list_workouts(
        db,
        current_user,
        query=q,
        tag=tag,
        track=track,
        sport=sport,
        source=source,
        min_duration_s=min_duration_s,
        max_duration_s=max_duration_s,
    )


@router.post("/estimate", response_model=WorkoutEstimate)
async def estimate_workout(payload: WorkoutSteps, current_user: User = Depends(get_current_user)) -> WorkoutEstimate:
    """Duration, TSS and profile of steps being edited; stores nothing."""
    return structure.estimate(
        payload.steps,
        track_length_m=payload.track_length_m,
        ftp_w=payload.ftp_w,
        sport=payload.sport,
        threshold_pace_s_per_km=payload.threshold_pace_s_per_km,
        lthr=payload.lthr,
        max_hr=payload.max_hr,
    )


@router.post("", response_model=WorkoutRead, status_code=status.HTTP_201_CREATED)
async def create_workout(
    payload: WorkoutWrite,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkoutRead:
    return await service.create_workout(db, current_user, payload)


@router.get("/{workout_id}", response_model=WorkoutRead)
async def get_workout(
    workout_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkoutRead:
    workout = await service.get_workout(db, current_user, workout_id)
    if workout is None:
        raise _NO_WORKOUT
    return workout


@router.patch("/{workout_id}", response_model=WorkoutRead)
async def update_workout(
    workout_id: uuid.UUID,
    payload: WorkoutUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkoutRead:
    try:
        updated = await service.update_workout(db, current_user, workout_id, payload)
    except service.NotAllowed:
        raise _FORBIDDEN from None
    except service.InvalidWorkout as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    if updated is None:
        raise _NO_WORKOUT
    return updated


@router.delete("/{workout_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workout(
    workout_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    try:
        deleted = await service.delete_workout(db, current_user, workout_id)
    except service.NotAllowed:
        raise _FORBIDDEN from None
    if not deleted:
        raise _NO_WORKOUT
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{workout_id}/duplicate", response_model=WorkoutRead, status_code=status.HTTP_201_CREATED)
async def duplicate_workout(
    workout_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkoutRead:
    """Copy a workout I can see into my own library."""
    copy = await service.duplicate_workout(db, current_user, workout_id)
    if copy is None:
        raise _NO_WORKOUT
    return copy


@router.get("/{workout_id}/export/{fmt}")
async def export_workout(
    workout_id: uuid.UUID,
    fmt: ExportFormat,
    athlete_id: uuid.UUID | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """The workout as a file, with the FTP and bests of `athlete_id` (one I
    can read; default: my own athlete) as of today."""
    if athlete_id is not None:
        athlete = await require_athlete_access(athlete_id, current_user, db)
    else:
        athlete = await self_athlete(db, current_user.id)
    export = await run_export(export_service.export_library_workout(db, current_user, workout_id, fmt, athlete))
    if export is None:
        raise _NO_WORKOUT
    return file_response(export)
