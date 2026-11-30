import { useState } from "react";
import { Gauge } from "lucide-react";
import { useTranslation } from "react-i18next";
import { errorMessage } from "../../api/errors";
import { Button, Card, SkeletonGroup, StatTile, useToast } from "../../components/ui";
import { localIsoDate } from "../../i18n/format";
import { useFormat } from "../../i18n/useFormat";
import { useCanEdit } from "../athletes/athleteScope";
import { useCurrentMetrics, useRecordMetrics } from "../athletes/useAthlete";
import { durationLabel } from "./format";
import {
  currentFtp,
  dismiss,
  fitIsTrustworthy,
  ftpSuggestion,
  isDismissed,
  PROFILE_DAYS,
  suggestedFtp,
  wPrimeKj,
  type FtpKind,
} from "./powerProfile";
import type { PowerProfile } from "./types";
import { usePowerProfile } from "./useActivities";
import { useQueryClient } from "@tanstack/react-query";

/** The share of a test's effort that is the FTP (`critical_power.TEST_PROTOCOLS`). */
const TEST_SHARE_PCT = { ramp_test: 75, test_8min: 90, test_20min: 95 } as const;

/** Critical power and W′ from the recent best efforts, and the FTPs they suggest. */
export function PowerProfileCard({ athleteId }: { athleteId: string }) {
  const { t } = useTranslation("activities");
  const fmt = useFormat();
  const profile = usePowerProfile(athleteId, PROFILE_DAYS);
  const weight = useCurrentMetrics(athleteId).data?.weight_kg?.value ?? null;
  // Only the athlete's side changes their FTP.
  const canEdit = useCanEdit();

  if (profile.isLoading) return <SkeletonGroup lines={3} />;
  if (!profile.data) return null;

  const fit = profile.data.critical_power;
  const indoorFtp = profile.data.indoor_ftp_current_w;

  return (
    <Card title={t("profile.title")} className="power-profile">
      <p className="ui-card__hint">{t("profile.description", { days: profile.data.days })}</p>
      {canEdit && (["ftp", "indoor"] as const).map((kind) => (
        <FtpSuggestionPrompt key={kind} athleteId={athleteId} profile={profile.data} kind={kind} />
      ))}
      {canEdit && <LthrSuggestionPrompt athleteId={athleteId} profile={profile.data} />}

      {fit ? (
        <>
          <div className="power-profile__tiles">
            <StatTile
              icon={<Gauge aria-hidden />}
              label={t("profile.cp")}
              value={fmt.number(fit.cp_w, 0)}
              unit="W"
              hint={weight ? t("profile.perKg", { value: fmt.number(fit.cp_w / weight, 2, 2) }) : undefined}
            />
            <StatTile label={t("profile.wPrime")} value={fmt.number(wPrimeKj(fit.w_prime_j), 1)} unit="kJ" />
            {profile.data.ftp_current_w != null && (
              <StatTile label={t("profile.ftp")} value={fmt.number(profile.data.ftp_current_w, 0)} unit="W" />
            )}
            {indoorFtp != null && (
              <StatTile label={t("profile.indoorFtp")} value={fmt.number(indoorFtp, 0)} unit="W" />
            )}
          </div>
          <p className="ui-card__hint">
            {t("profile.fitNote", { points: fit.points, r2: fmt.number(fit.r_squared, 3, 3) })}
            {!fitIsTrustworthy(profile.data) && ` ${t("profile.fitLoose")}`}
          </p>
        </>
      ) : (
        <p className="ui-card__hint">{t("profile.noFit")}</p>
      )}
    </Card>
  );
}

/** "Your data suggests…" for one FTP (regular from outdoor rides, indoor from indoor ones). */
function FtpSuggestionPrompt({ athleteId, profile, kind }: { athleteId: string; profile: PowerProfile; kind: FtpKind }) {
  const { t } = useTranslation("activities");
  const fmt = useFormat();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const record = useRecordMetrics(athleteId);
  const [, rerender] = useState(0);

  const suggestion = ftpSuggestion(profile, kind);
  const watts = suggestedFtp(profile, kind);
  if (!suggestion || watts == null || isDismissed(athleteId, watts, kind)) return null;
  const current = currentFtp(profile, kind);
  const indoor = kind === "indoor";

  async function applySuggestion() {
    try {
      await record.mutateAsync({ effective_date: localIsoDate(), [indoor ? "indoor_ftp_w" : "ftp_w"]: watts });
      // The new FTP changes rides' TSS and the load model.
      for (const key of ["power-profile", "training-load", "activity-analysis", "activities"]) {
        await queryClient.invalidateQueries({ queryKey: [key] });
      }
      toast({ title: t(indoor ? "profile.indoorUpdated" : "profile.updated", { watts }), tone: "success" });
    } catch (error) {
      toast({ title: errorMessage(error), tone: "error" });
    }
  }

  const text = indoor
    ? profile.indoor_ftp_current_w != null
      ? t("profile.indoorSuggest", { watts, current: fmt.number(current, 0) })
      : t("profile.indoorSuggestNone", { watts, current: fmt.number(current, 0) })
    : current == null
      ? t("profile.suggestNone", { watts })
      : t("profile.suggest", { watts, current: fmt.number(current, 0) });

  return (
    <div className="power-profile__suggestion" role="status">
      <p>
        {text}{" "}
        <span className="power-profile__basis">
          {suggestion.basis === "ramp_test" || suggestion.basis === "test_8min" || suggestion.basis === "test_20min"
            ? t("profile.basisTest", {
                test: t(`profile.tests.${suggestion.basis}`),
                date: fmt.date(suggestion.source_date, "medium"),
                share: TEST_SHARE_PCT[suggestion.basis],
                duration: durationLabel(suggestion.source_duration_s ?? 1200),
                power: fmt.number(suggestion.source_power_w ?? suggestion.ftp_w, 0),
              })
            : suggestion.basis === "critical_power"
            ? t("profile.basisCp", { power: fmt.number(suggestion.cp_w ?? suggestion.ftp_w / 0.96, 0) })
            : suggestion.basis === "best_60min"
            ? t("profile.basisHour", { power: fmt.number(suggestion.source_power_w ?? suggestion.ftp_w, 0) })
            : t("profile.basis", {
                duration: durationLabel(suggestion.source_duration_s ?? 1200),
                power: fmt.number(suggestion.source_power_w ?? suggestion.ftp_w / 0.95, 0),
              })}
        </span>
      </p>
      <div className="power-profile__actions">
        <Button size="sm" onClick={applySuggestion} loading={record.isPending}>
          {t(indoor ? "profile.indoorUpdate" : "profile.update", { watts })}
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            dismiss(athleteId, watts, kind);
            rerender((n) => n + 1);
          }}
        >
          {t("profile.notNow")}
        </Button>
      </div>
    </div>
  );
}

/** The LTHR a done 20-minute FTP test gives (95 % of its heart rate over the best 20 minutes of power). */
function LthrSuggestionPrompt({ athleteId, profile }: { athleteId: string; profile: PowerProfile }) {
  const { t } = useTranslation("activities");
  const fmt = useFormat();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const record = useRecordMetrics(athleteId);
  const [, rerender] = useState(0);

  const suggestion = profile.lthr_suggestion;
  if (!suggestion || isDismissed(athleteId, suggestion.lthr, "lthr")) return null;
  const bpm = suggestion.lthr;
  const current = profile.lthr_current ?? null;

  async function applySuggestion() {
    try {
      await record.mutateAsync({ effective_date: localIsoDate(), lthr: bpm });
      // The LTHR scores rides without power and runs by heart rate.
      for (const key of ["power-profile", "running-profile", "training-load", "activity-analysis", "activities"]) {
        await queryClient.invalidateQueries({ queryKey: [key] });
      }
      toast({ title: t("profile.lthrUpdated", { bpm }), tone: "success" });
    } catch (error) {
      toast({ title: errorMessage(error), tone: "error" });
    }
  }

  return (
    <div className="power-profile__suggestion" role="status">
      <p>
        {current == null ? t("profile.lthrSuggestNone", { bpm }) : t("profile.lthrSuggest", { bpm, current: fmt.number(current, 0) })}{" "}
        <span className="power-profile__basis">{t("profile.lthrBasis", { date: fmt.date(suggestion.source_date, "medium") })}</span>
      </p>
      <div className="power-profile__actions">
        <Button size="sm" onClick={applySuggestion} loading={record.isPending}>
          {t("profile.lthrUpdate", { bpm })}
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            dismiss(athleteId, bpm, "lthr");
            rerender((n) => n + 1);
          }}
        >
          {t("profile.notNow")}
        </Button>
      </div>
    </div>
  );
}
