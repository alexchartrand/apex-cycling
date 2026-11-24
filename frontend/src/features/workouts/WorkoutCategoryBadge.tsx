import { useTranslation } from "react-i18next";
import { TypeBadge } from "../activities/TypeBadge";
import { workoutCategory, type WorkoutSummary } from "./types";

/** The workout's kind (cycling, track cycling, running, gym), coloured like the log's activity types. */
export function WorkoutCategoryBadge({ workout }: { workout: Pick<WorkoutSummary, "sport" | "is_track"> }) {
  const { t } = useTranslation("workouts");
  const category = workoutCategory(workout);
  return <TypeBadge type={category} label={t(`categories.${category}`)} />;
}
