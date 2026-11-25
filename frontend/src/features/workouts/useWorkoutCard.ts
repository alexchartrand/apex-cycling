import { useTranslation } from "react-i18next";
import { useFormat } from "../../i18n/useFormat";
import { useRecords } from "../records/useRecords";
import { renderPng, saveImage, type ShareOutcome } from "../share/renderShareCard";
import { useActiveOneRms, useEstimateFtp, useRunThresholds } from "./useWorkouts";
import { bestTimes, CARD_LAYOUTS, drawWorkoutCard, workoutCardFileName, workoutCardModel, type WorkoutCardInput, type WorkoutCardSize, type WorkoutCardTexts } from "./workoutCard";

export type WorkoutCardSource = Omit<WorkoutCardInput, "ftpW" | "bests" | "oneRms">;

/**
 * Makes the workout card for the active athlete: watts from their current FTP
 * (a plan's own estimate used the FTP on its day, which is the same unless it
 * changed since) and a track step's time from their records board.
 */
export function useWorkoutCard(athleteId: string | undefined) {
  const { t } = useTranslation("workouts");
  const { t: tr } = useTranslation("records");
  const fmt = useFormat();
  const ftpW = useEstimateFtp();
  const thresholdPaceS = useRunThresholds().threshold_pace_s_per_km;
  const records = useRecords(athleteId ?? "");
  const oneRms = useActiveOneRms();

  const texts: WorkoutCardTexts = {
    brand: t("card.brand"),
    kind: (kind) => t(`kinds.${kind}`),
    repeat: (count) => t("steps.times", { count }),
    laps: (count) => t("steps.laps", { count }),
    open: t("card.open"),
    event: (key) => tr(`events.${key}`),
    start: (start) => tr(`startTypes.${start}`),
    rpe: (value) => t("steps.rpe", { value }),
    best: (time) => t("card.best", { time }),
    tss: (value) => t("tssValue", { value }),
    ftp: (watts) => t("card.ftp", { watts }),
    noFtp: t("card.noFtp"),
    units: {
      ftpPct: t("units.ftpPct"),
      w: t("units.w"),
      rpm: t("units.rpm"),
      perKm: t("units.perKm"),
      thresholdPct: t("units.thresholdPct"),
      lthrPct: t("units.lthrPct"),
      maxHrPct: t("units.maxHrPct"),
      bpm: t("units.bpm"),
    },
    lift: (key) => t(`lifts.${key}` as "lifts.back_squat"),
    strength: {
      perSide: t("steps.perSide"),
      rest: (time) => t("steps.rest", { time }),
      oneRm: (value) => t("steps.oneRm", { value }),
      rir: (value) => t("steps.rir", { value }),
      kg: "kg",
    },
  };

  return async function makeCard(source: WorkoutCardSource, size: WorkoutCardSize): Promise<ShareOutcome> {
    const model = workoutCardModel({ ...source, ftpW, thresholdPaceS, oneRms, bests: bestTimes(records.data ?? []) }, texts, fmt);
    const layout = CARD_LAYOUTS[size];
    const blob = await renderPng(layout.width, layout.height, (ctx) => drawWorkoutCard(ctx, model, size, (count) => t("card.more", { count })));
    // A real download, not the share sheet: the card is a file to print or set as wallpaper.
    saveImage(blob, workoutCardFileName(source.name, size));
    return "downloaded";
  };
}
