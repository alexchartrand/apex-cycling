import { useTranslation } from "react-i18next";
import { Card } from "../../components/ui";
import { paceText, raceTime } from "../../i18n/format";
import type { BestEffort } from "../activities/types";
import { isRunningDistanceKey, paceOver } from "./distances";
import "./Running.css";

/** A run's own best efforts: distance, time and pace. */
export function BestEffortsCard({ efforts }: { efforts: BestEffort[] }) {
  const { t } = useTranslation(["activities", "running"]);
  return (
    <Card as="section" title={t("activity.stats.bestEfforts")}>
      <table className="running-table">
        <thead>
          <tr>
            <th scope="col">{t("running:efforts.distance")}</th>
            <th scope="col">{t("running:efforts.time")}</th>
            <th scope="col">{t("running:efforts.pace")}</th>
          </tr>
        </thead>
        <tbody>
          {efforts.map((effort) => (
            <tr key={effort.distance_key}>
              <th scope="row">{isRunningDistanceKey(effort.distance_key) ? t(`running:distances.${effort.distance_key}`) : effort.distance_key}</th>
              <td>{raceTime(effort.time_s)}</td>
              <td>{paceText(paceOver(effort.distance_m, effort.time_s))} /km</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
