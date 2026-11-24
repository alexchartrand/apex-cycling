import { useTranslation } from "react-i18next";
import { Card } from "../../components/ui";
import { paceText } from "../../i18n/format";
import { useFormat } from "../../i18n/useFormat";
import type { ZoneDistribution } from "./types";

const POWER_ZONE_KEYS = ["z1", "z2", "z3", "z4", "z5", "z6", "z7"] as const;
const HR_ZONE_KEYS = ["z1", "z2", "z3", "z4", "z5"] as const;

/**
 * Time spent in each zone as proportional bars (plain markup: they read well
 * at any size). Pace zones have their limits in m/s and read as paces
 * (zone 1 is the slowest); `hrBasis` "lthr" says the heart-rate zones are
 * shares of the threshold heart rate.
 */
export function ZoneBars({
  kind,
  zones,
  unit,
  hrBasis = "max_hr",
}: {
  kind: "power" | "hr" | "pace";
  zones: ZoneDistribution;
  unit: string;
  hrBasis?: "max_hr" | "lthr";
}) {
  const { t } = useTranslation("activities");
  const fmt = useFormat();
  const total = zones.seconds.reduce((a, b) => a + b, 0);
  const names = kind === "hr" ? HR_ZONE_KEYS : POWER_ZONE_KEYS;
  const title =
    kind === "power" ? t("activity.zones.power") : kind === "pace" ? t("activity.zones.pace") : hrBasis === "lthr" ? t("activity.zones.hrLthr") : t("activity.zones.hr");
  const limit = (value: number) => (kind === "pace" ? `${paceText(1000 / value)} ${unit}` : `${fmt.number(value, 0)} ${unit}`);

  return (
    <Card as="section" title={title}>
      <ul className="zone-bars">
        {zones.seconds.map((seconds, index) => {
          const key = names[index];
          const upper = zones.limits[index];
          const range =
            kind === "pace"
              ? upper == null
                ? t("activity.zones.fasterThan", { value: limit(zones.limits[index - 1]) })
                : t("activity.zones.slowerThan", { value: limit(upper) })
              : upper == null
                ? t("activity.zones.above", { value: limit(zones.limits[index - 1]) })
                : t("activity.zones.upTo", { value: limit(upper) });
          const name =
            kind === "power"
              ? t(`activity.zones.powerNames.${key}`)
              : kind === "pace"
                ? t(`activity.zones.paceNames.${key}`)
                : t(`activity.zones.hrNames.${key as (typeof HR_ZONE_KEYS)[number]}`);
          const share = total > 0 ? seconds / total : 0;
          return (
            <li key={key} className="zone-bars__row">
              <span className="zone-bars__name">
                <strong>{t("activity.zones.zone", { n: index + 1 })}</strong> {name}
                <span className="zone-bars__range">{range}</span>
              </span>
              <span className="zone-bars__track" aria-hidden>
                <span className="zone-bars__fill" style={{ width: `${share * 100}%`, background: `var(--chart-${(index % 6) + 1})` }} />
              </span>
              <span className="zone-bars__value">
                {fmt.duration(seconds)} <span className="zone-bars__share">{fmt.number(share * 100, 0)}%</span>
              </span>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
