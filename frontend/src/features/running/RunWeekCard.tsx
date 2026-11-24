import { ArrowRight, Footprints, Route } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { ButtonLink, Card, StatTile } from "../../components/ui";
import { useFormat } from "../../i18n/useFormat";
import { typeFeatures } from "../activities/activityTypes";
import { useActivitiesRange } from "../activities/useActivities";
import { useAthletePath } from "../athletes/athleteScope";
import { weekRuns } from "./weekRuns";

/** Home, for runners: this week's runs and distance, and a way to the Running page. */
export function RunWeekCard({ athleteId }: { athleteId: string }) {
  const { t } = useTranslation("running");
  const fmt = useFormat();
  const path = useAthletePath();
  const [now] = useState(() => new Date());
  const monday = useMemo(() => {
    const day = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    day.setDate(day.getDate() - ((day.getDay() + 6) % 7));
    return day;
  }, [now]);
  const activities = useActivitiesRange(athleteId, { start: monday.toISOString() });
  const week = weekRuns((activities.data ?? []).filter((a) => typeFeatures(a.activity_type).running));

  return (
    <Card
      as="section"
      title={t("home.title")}
      actions={
        <ButtonLink to={path("/running")} size="sm" variant="secondary" iconRight={<ArrowRight aria-hidden />}>
          {t("home.open")}
        </ButtonLink>
      }
    >
      {week.runs === 0 ? (
        <p className="ui-card__hint">{t("home.noRuns")}</p>
      ) : (
        <div className="running-profile__tiles">
          <StatTile label={t("home.runs")} icon={<Footprints aria-hidden />} value={week.runs} />
          <StatTile label={t("home.distance")} icon={<Route aria-hidden />} value={fmt.number(week.distanceM / 1000, 1)} unit="km" />
        </div>
      )}
    </Card>
  );
}
