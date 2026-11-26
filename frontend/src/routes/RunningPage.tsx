import { Footprints } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { Button, Card, EmptyState, PageHeader, Select, SkeletonGroup, StatTile, useToast } from "../components/ui";
import { rangeBounds, type RangeKey } from "../features/activities/powerCurve";
import type { ThresholdPaceSuggestion } from "../features/activities/types";
import { useAthletePath, useCanEdit } from "../features/athletes/athleteScope";
import { useActiveAthlete } from "../features/athletes/useActiveAthlete";
import { useRecordMetrics } from "../features/athletes/useAthlete";
import { isRunningDistanceKey, paceOver } from "../features/running/distances";
import { effortRows } from "../features/running/pace";
import { usePaceCurve, useRunningProfile } from "../features/running/useRunning";
import { errorMessage } from "../api/errors";
import { localIsoDate, paceText, raceTime } from "../i18n/format";
import { useFormat } from "../i18n/useFormat";
import "../features/running/Running.css";

type CompareMode = "none" | "before" | "allTime";

const RANGES: RangeKey[] = ["28d", "90d", "365d", "all"];
const RANGE_DAYS: Record<RangeKey, number> = { "28d": 28, "90d": 90, "365d": 365, all: 0 };

/** Running: best efforts per distance (period vs another), critical speed and threshold, race predictions. */
export function RunningPage() {
  const path = useAthletePath();
  const canEdit = useCanEdit();
  const { t } = useTranslation(["running", "activities", "common"]);
  const fmt = useFormat();
  const athleteId = useActiveAthlete().data?.id ?? "";

  const [range, setRange] = useState<RangeKey>("90d");
  const [compare, setCompare] = useState<CompareMode>("before");
  const [now] = useState(() => new Date());
  const selected = useMemo(() => rangeBounds(range, now), [range, now]);
  const previous = useMemo(() => (range === "all" ? null : rangeBounds(range, now, RANGE_DAYS[range])), [range, now]);
  const comparedBounds = compare === "before" ? previous : compare === "allTime" ? {} : null;

  const main = usePaceCurve(athleteId, selected);
  const other = usePaceCurve(athleteId, comparedBounds ?? {}, comparedBounds !== null);
  const profileDays = range === "all" ? 365 : Math.max(RANGE_DAYS[range], 28);
  const profile = useRunningProfile(athleteId, profileDays);
  const record = useRecordMetrics(athleteId);
  const { toast } = useToast();

  const rows = effortRows(main.data ?? [], comparedBounds ? (other.data ?? []) : []);
  const noRuns = main.data?.length === 0 && (comparedBounds === null || other.data?.length === 0);
  const suggestion = profile.data?.threshold_pace_suggestion;
  const lthr = profile.data?.lthr_suggestion;
  const suggestionHint = (s: ThresholdPaceSuggestion): string => {
    const date = fmt.date(s.source_date, "medium");
    if (s.basis === "test_30min") return t("profile.suggestionFrom30min", { date, pace: paceText(s.source_pace_s_per_km) });
    if (s.basis === "test_5k" || s.basis === "test_3k")
      return t("profile.suggestionFromDistanceTest", { test: t(`profile.tests.${s.basis}`), date, time: raceTime(s.source_time_s) });
    return s.basis === "critical_speed" ? t("profile.suggestionFromCs") : t("profile.suggestionFromRiegel");
  };
  const cs = profile.data?.critical_speed;
  const label = (key: string) => (isRunningDistanceKey(key) ? t(`distances.${key}`) : key);

  return (
    <>
      <PageHeader title={t("page.title")} description={t("page.description")} />

      <Card className="running-page__filters">
        <Select label={t("page.range")} value={range} onChange={(e) => setRange(e.target.value as RangeKey)}>
          {RANGES.map((key) => (
            <option key={key} value={key}>
              {t(`activities:power.ranges.${key}`)}
            </option>
          ))}
        </Select>
        <Select label={t("page.compareWith")} value={compare} onChange={(e) => setCompare(e.target.value as CompareMode)}>
          <option value="none">{t("activities:power.compareModes.none")}</option>
          {range !== "all" && <option value="before">{t("activities:power.compareModes.before")}</option>}
          <option value="allTime">{t("activities:power.compareModes.allTime")}</option>
        </Select>
      </Card>

      {main.isLoading && <SkeletonGroup lines={6} />}
      {main.isError && <p role="alert">{t("common:loadError")}</p>}
      {noRuns && <EmptyState icon={<Footprints aria-hidden />} title={t("page.title")} description={t("page.empty")} />}

      {main.data && !noRuns && (
        <div className="running-page">
          <Card as="section" title={t("efforts.title")}>
            <p className="ui-card__hint">{t("efforts.description")}</p>
            <table className="running-table">
              <thead>
                <tr>
                  <th scope="col">{t("efforts.distance")}</th>
                  <th scope="col">{t("efforts.time")}</th>
                  <th scope="col">{t("efforts.pace")}</th>
                  {comparedBounds && <th scope="col">{t("efforts.previous")}</th>}
                  {comparedBounds && <th scope="col">{t("efforts.change")}</th>}
                  <th scope="col">{t("efforts.set")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(({ key, point, before, changePct }) => (
                  <tr key={key}>
                    <th scope="row">{label(key)}</th>
                    <td>{point ? raceTime(point.time_s) : t("efforts.none")}</td>
                    <td>{point ? `${paceText(paceOver(point.distance_m, point.time_s))} /km` : t("efforts.none")}</td>
                    {comparedBounds && <td>{before ? raceTime(before.time_s) : t("efforts.none")}</td>}
                    {comparedBounds && (
                      <td className={changePct == null ? undefined : changePct >= 0 ? "running-table__change--up" : "running-table__change--down"}>
                        {changePct == null ? t("efforts.none") : `${changePct >= 0 ? "+" : "−"}${fmt.number(Math.abs(changePct), 1)}%`}
                      </td>
                    )}
                    <td>{point ? <Link to={path(`/activities/${point.activity_id}`)}>{fmt.date(new Date(point.start_time), "medium")}</Link> : t("efforts.none")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>

          {profile.data && (
            <Card as="section" title={t("profile.title")}>
              <p className="ui-card__hint">{t("profile.description", { days: profile.data.days })}</p>
              <div className="running-profile__tiles">
                <StatTile
                  label={t("profile.current")}
                  value={profile.data.threshold_pace_current_s_per_km ? paceText(profile.data.threshold_pace_current_s_per_km) : t("profile.notSet")}
                  unit={profile.data.threshold_pace_current_s_per_km ? "/km" : undefined}
                />
                {cs && (
                  <StatTile
                    label={t("profile.criticalSpeed")}
                    value={paceText(1000 / cs.cs_mps)}
                    unit="/km"
                    hint={t("profile.criticalSpeedHint", { r2: fmt.number(cs.r_squared, 2, 2) })}
                  />
                )}
                {cs && <StatTile label={t("profile.dPrime")} value={fmt.number(cs.d_prime_m, 0)} unit="m" hint={t("profile.dPrimeHint")} />}
              </div>
              {!cs && <p className="ui-card__hint">{t("profile.noFit")}</p>}
              {suggestion && (
                <div className="running-profile__suggestion">
                  <StatTile
                    label={t("profile.suggestion")}
                    tone="highlight"
                    value={paceText(suggestion.threshold_pace_s_per_km)}
                    unit="/km"
                    hint={suggestionHint(suggestion)}
                  />
                  {canEdit && (
                    <Button
                      variant="secondary"
                      loading={record.isPending}
                      onClick={async () => {
                        try {
                          await record.mutateAsync({ effective_date: localIsoDate(), threshold_pace_s_per_km: Math.round(suggestion.threshold_pace_s_per_km) });
                          toast({ title: t("profile.applied"), tone: "success" });
                        } catch (error) {
                          toast({ title: errorMessage(error), tone: "error" });
                        }
                      }}
                    >
                      {t("profile.apply")}
                    </Button>
                  )}
                </div>
              )}
              {lthr && (
                <div className="running-profile__suggestion">
                  <StatTile
                    label={t("profile.lthrSuggestion")}
                    tone="highlight"
                    value={fmt.number(lthr.lthr, 0)}
                    unit={t("profile.bpm")}
                    hint={
                      profile.data.lthr_current
                        ? t("profile.lthrFromTestWithCurrent", { date: fmt.date(lthr.source_date, "medium"), current: fmt.number(profile.data.lthr_current, 0) })
                        : t("profile.lthrFromTest", { date: fmt.date(lthr.source_date, "medium") })
                    }
                  />
                  {canEdit && (
                    <Button
                      variant="secondary"
                      loading={record.isPending}
                      onClick={async () => {
                        try {
                          await record.mutateAsync({ effective_date: localIsoDate(), lthr: lthr.lthr });
                          toast({ title: t("profile.lthrApplied"), tone: "success" });
                        } catch (error) {
                          toast({ title: errorMessage(error), tone: "error" });
                        }
                      }}
                    >
                      {t("profile.apply")}
                    </Button>
                  )}
                </div>
              )}
            </Card>
          )}

          {profile.data && (
            <Card as="section" title={t("predictions.title")}>
              <p className="ui-card__hint">{t("predictions.description")}</p>
              {profile.data.predictions.length === 0 ? (
                <p className="ui-card__hint">{t("predictions.empty")}</p>
              ) : (
                <ul className="running-predictions">
                  {profile.data.predictions.map((prediction) => (
                    <li key={prediction.distance_key}>
                      <span>{label(prediction.distance_key)}</span>
                      <span className="running-predictions__time">{raceTime(prediction.time_s)}</span>
                      <span className="running-predictions__from">
                        {paceText(paceOver(prediction.distance_m, prediction.time_s))} /km · {t("predictions.from", { distance: label(prediction.source_key) })}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          )}
        </div>
      )}
    </>
  );
}
