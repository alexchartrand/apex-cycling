import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { Badge, Card, SkeletonGroup } from "../../components/ui";
import { GearPicker } from "../equipment/GearPicker";
import type { Bike } from "../equipment/types";
import { useBikes } from "../equipment/useEquipment";
import { ActivityNotes } from "./ActivityNotes";
import { linksToSession, typeFeatures } from "./activityTypes";
import { ActivityStats } from "./ActivityStats";
import { CurveChart } from "./CurveChart";
import { compareCurves } from "./powerCurve";
import type { Gearing, SessionOverlay } from "./sessionOverlay";
import { SessionLinkPanel } from "./SessionLinkPanel";
import { StreamChart } from "./StreamChart";
import { TypeBadge } from "./TypeBadge";
import type { Activity, ActivityType } from "./types";
import { useActivityAnalysis, useActivityGear, useActivityStreams } from "./useActivities";
import { ZoneBars } from "./ZoneBars";
import { BestEffortsCard } from "../running/BestEffortsCard";
import "./Activities.css";

/**
 * Everything about one recording: stats, the streams, zones, its power curve,
 * the sqorz link and the athlete's notes. Shown on the ride's own page and on
 * the Ride tab of the session it is linked to, which shows the streams on its
 * Overview instead (`streams={false}`).
 *
 * What is shown follows the activity's type (`TYPE_FEATURES`): the chart's
 * channels, power zones and curve, and — for a track ride that isn't a linked
 * sqorz session — a gear for the cadence it implies at the recorded speed.
 */
export function RecordingView({
  athleteId,
  activity,
  canEdit,
  streams = true,
}: {
  athleteId: string;
  activity: Activity;
  canEdit: boolean;
  streams?: boolean;
}) {
  const { t } = useTranslation("activities");
  const analysis = useActivityAnalysis(athleteId, activity.id);
  const features = typeFeatures(activity.activity_type);
  // A linked ride takes its session's gear (set on the session page).
  const ownGear = features.gearing && activity.external_event_id === null;
  const bikes = useBikes(ownGear ? athleteId : "");
  const gear = useActivityGear(athleteId, activity.id);
  const gearing = useMemo(() => (ownGear ? rideGearing(activity.gear_setup_id, bikes.data ?? []) : undefined), [ownGear, activity.gear_setup_id, bikes.data]);

  const power = analysis.data;
  const curveRows = power && features.power ? compareCurves(power.power_curve.map((p) => ({ ...p, activity_id: activity.id, start_time: "" })), []) : [];

  return (
    <div className="recording-view">
      <div className="recording-view__badges">
        <TypeBadge type={activity.activity_type} />
        {activity.activity_type_manual && <span className="ui-card__hint">{t("types.manual")}</span>}
        {activity.source === "strava" && <Badge tone="accent">{t("sourceOnly.strava")}</Badge>}
      </div>
      <ActivityStats activity={activity} analysis={power} />
      {features.power && activity.has_power && power && power.ftp_w == null && <p className="ui-card__hint">{t("activity.hints.noFtp")}</p>}
      {features.running && power && power.threshold_pace_s_per_km == null && power.lthr == null && (
        <p className="ui-card__hint">{t("activity.hints.noThreshold")}</p>
      )}

      {ownGear && bikes.data && (canEdit || activity.gear_setup_id) && (
        <RideGear
          bikes={bikes.data}
          activity={activity}
          disabled={!canEdit}
          onChange={gear.mutateAsync}
          pending={gear.isPending}
          error={gear.error}
        />
      )}

      {streams && <RecordingStreams athleteId={athleteId} activityId={activity.id} type={activity.activity_type} gearing={gearing} />}

      {power && (
        <div className="recording-view__zones">
          {!features.power ? null : power.power_zones ? (
            <ZoneBars kind="power" zones={power.power_zones} unit="W" />
          ) : (
            activity.has_power && (
              <Card title={t("activity.zones.power")}>
                <p className="ui-card__hint">{t("activity.zones.needFtp")}</p>
              </Card>
            )
          )}
          {features.running && power.pace_zones && <ZoneBars kind="pace" zones={power.pace_zones} unit="/km" />}
          {power.hr_zones ? (
            <ZoneBars kind="hr" zones={power.hr_zones} unit="bpm" hrBasis={power.hr_zone_basis} />
          ) : (
            activity.has_heart_rate && (
              <Card title={t("activity.zones.hr")}>
                <p className="ui-card__hint">{t("activity.zones.needMaxHr")}</p>
              </Card>
            )
          )}
        </div>
      )}

      {features.running && power?.best_efforts && power.best_efforts.length > 0 && <BestEffortsCard efforts={power.best_efforts} />}

      {curveRows.length > 0 && (
        <Card title={t("activity.curve.title")}>
          <p className="ui-card__hint">{t("activity.curve.description")}</p>
          <CurveChart rows={curveRows} unit="W" seriesA={t("activity.curve.title")} emptyMessage={t("power.empty")} />
        </Card>
      )}

      <div className="recording-view__side">
        {/* Still shown on an older link of another type, so it can be undone. */}
        {(linksToSession(activity.activity_type) || activity.external_event_id !== null) && (
          <SessionLinkPanel athleteId={athleteId} activity={activity} canEdit={canEdit} />
        )}
        {canEdit && <ActivityNotes key={`${activity.id}-${activity.rpe}-${activity.notes}`} athleteId={athleteId} activity={activity} />}
      </div>
    </div>
  );
}

/** The ride's own gear: its development for the whole recording, none when unset or deleted. */
function rideGearing(gearId: string | null, bikes: Bike[]): Gearing {
  const gear = gearId ? bikes.flatMap((bike) => bike.gears).find((candidate) => candidate.id === gearId) : undefined;
  return { sessionDevelopmentM: gear?.development_m ?? null, efforts: [] };
}

function RideGear({
  bikes,
  activity,
  disabled,
  onChange,
  pending,
  error,
}: {
  bikes: Bike[];
  activity: Activity;
  disabled: boolean;
  onChange: (gearId: string | null) => Promise<unknown>;
  pending: boolean;
  error: unknown;
}) {
  const { t } = useTranslation("equipment");
  return (
    <div className="recording-view__gear">
      <GearPicker
        bikes={bikes}
        value={activity.gear_setup_id}
        onChange={onChange}
        label={t("picker.session")}
        emptyLabel={t("picker.none")}
        pending={pending}
        error={error}
        disabled={disabled}
      />
      {activity.gear_setup_id && <p className="ui-card__hint">{t("picker.rideEstimate")}</p>}
    </div>
  );
}

/**
 * A recording's streams chart, loading its samples, charted as its `type`
 * calls for; `session` lays a linked session over it, `gearing` is an unlinked
 * ride's own gear.
 */
export function RecordingStreams({
  athleteId,
  activityId,
  type,
  session,
  gearing,
}: {
  athleteId: string;
  activityId: string;
  type: ActivityType;
  session?: SessionOverlay;
  gearing?: Gearing;
}) {
  const { t } = useTranslation("equipment");
  const streams = useActivityStreams(athleteId, activityId);
  if (streams.isLoading) return <SkeletonGroup lines={5} />;
  if (!streams.data) return null;
  const noSpeed = gearing?.sessionDevelopmentM != null && streams.data.speed_mps === null;
  return (
    <>
      {noSpeed && <p className="ui-card__hint">{t("picker.rideNoSpeed")}</p>}
      <StreamChart streams={streams.data} type={type} session={session} gearing={gearing} />
    </>
  );
}
