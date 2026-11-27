import { ChevronDown } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button, Menu, MenuCheckboxItem, MenuItem, MenuLabel, MenuSeparator } from "../../components/ui";
import { SPORT_DEFS, type Sport } from "../sports/registry";
import { chipSports, FILTER_GROUPS, sportState } from "./logFilter";
import type { ActivityType } from "./types";
import "./ActivityTypes.css";

/**
 * The Log's filter: "All" plus a chip per sport the athlete does, and every
 * exact type in a menu (which also serves as the colour key). `shown` null = everything.
 */
export function LogTypeFilter({
  sports,
  shown,
  onChange,
  onToggleSport,
  onToggleType,
}: {
  sports: ReadonlySet<Sport>;
  shown: ReadonlySet<ActivityType> | null;
  onChange: (next: null) => void;
  onToggleSport: (sport: Sport) => void;
  onToggleType: (type: ActivityType) => void;
}) {
  const { t } = useTranslation(["activities", "settings"]);
  const chips = chipSports(sports);
  return (
    <div className="type-legend" role="group" aria-label={t("log.filter")}>
      {chips.length > 0 && (
        <>
          <button type="button" className="type-legend__toggle type-legend__toggle--all" aria-pressed={shown === null} onClick={() => onChange(null)}>
            {t("log.showAll")}
          </button>
          {chips.map((sport) => {
            const Icon = SPORT_DEFS[sport].icon;
            const state = sportState(shown, sport);
            return (
              <button
                key={sport}
                type="button"
                className={`type-legend__toggle type-${SPORT_DEFS[sport].activityTypes[0]}`}
                aria-pressed={state === "on" ? true : state === "partial" ? "mixed" : false}
                onClick={() => onToggleSport(sport)}
              >
                <Icon aria-hidden />
                {t(`settings:sports.names.${sport}`)}
              </button>
            );
          })}
        </>
      )}
      <Menu
        align="start"
        trigger={
          <Button variant="ghost" size="sm" iconRight={<ChevronDown aria-hidden />}>
            {shown ? t("log.typesCount", { count: shown.size }) : chips.length > 0 ? t("log.moreTypes") : t("log.filterTypes")}
          </Button>
        }
      >
        {shown && (
          <>
            <MenuItem onSelect={() => onChange(null)}>{t("log.showEverything")}</MenuItem>
            <MenuSeparator />
          </>
        )}
        {FILTER_GROUPS.map((group) => (
          <div key={group.key} role="group">
            <MenuLabel>{group.key === "other" ? t("log.otherTypes") : t(`settings:sports.names.${group.key}`)}</MenuLabel>
            {group.types.map((type) => (
              <MenuCheckboxItem
                key={type}
                checked={shown?.has(type) ?? false}
                onCheckedChange={() => onToggleType(type)}
                icon={<span className={`type-legend__dot type-${type}`} aria-hidden />}
              >
                {t(`types.${type}.name`)}
              </MenuCheckboxItem>
            ))}
          </div>
        ))}
      </Menu>
    </div>
  );
}
