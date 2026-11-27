import { useTranslation } from "react-i18next";
import { typeIcon } from "./activityTypes";
import type { ActivityType } from "./types";
import "./ActivityTypes.css";

/** The activity type as a coloured pill with its icon; `label` replaces the type's name. */
export function TypeBadge({ type, short = false, label }: { type: ActivityType; short?: boolean; label?: string }) {
  const { t } = useTranslation("activities");
  const Icon = typeIcon(type);
  return (
    <span className={`type-badge type-${type}`}>
      <Icon aria-hidden />
      {label ?? t(short ? `types.${type}.short` : `types.${type}.name`)}
    </span>
  );
}
