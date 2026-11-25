import { Trash2 } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { errorMessage } from "../../api/errors";
import { Button, Card, DataTable, IconButton, Input, SegmentedControl, Select, useToast, type DataTableColumn } from "../../components/ui";
import { localIsoDate } from "../../i18n/format";
import { useFormat } from "../../i18n/useFormat";
import { estimatedOneRm, MAX_ESTIMATE_REPS } from "../athletes/lifts";
import type { AthleteLift, AthleteLiftPayload } from "../athletes/types";
import { useDeleteLift, useLifts, useRecordLift } from "../athletes/useAthlete";
import { LIFT_KEYS, type LiftKey } from "../workouts/types";

type Mode = "set" | "max";

/** Blank → null, else the number (comma decimals too). */
const parse = (text: string) => (text.trim() === "" ? null : Number(text.replace(",", ".")));

/**
 * The athlete's 1RMs: a tested max, or a set they lifted (kg × reps, reps in
 * reserve) that gives an estimate. Gym steps in % of 1RM show in kg from
 * these, and the AI coach prescribes from them.
 */
export function LiftsSettings({ athleteId }: { athleteId: string }) {
  const { t } = useTranslation("settings");
  const { t: tw } = useTranslation("workouts");
  const { t: tc } = useTranslation("common");
  const fmt = useFormat();
  const { toast } = useToast();
  const lifts = useLifts(athleteId);
  const record = useRecordLift(athleteId);
  const remove = useDeleteLift(athleteId);

  const [mode, setMode] = useState<Mode>("set");
  const [date, setDate] = useState(localIsoDate);
  const [lift, setLift] = useState<LiftKey>("back_squat");
  const [kg, setKg] = useState("");
  const [reps, setReps] = useState("5");
  const [rir, setRir] = useState("");

  const kgValue = parse(kg);
  const repsValue = parse(reps);
  const rirValue = parse(rir) ?? 0;
  const estimate = mode === "set" && kgValue != null && repsValue != null ? estimatedOneRm(kgValue, repsValue, rirValue) : null;
  const valid = kgValue != null && kgValue > 0 && kgValue <= 500 && (mode === "max" || estimate != null);

  const current = useMemo(() => {
    const latest = new Map<string, AthleteLift>();
    for (const row of [...(lifts.data ?? [])].sort((a, b) => a.effective_date.localeCompare(b.effective_date))) latest.set(row.lift_key, row);
    return [...latest.values()];
  }, [lifts.data]);

  const liftName = (key: string) => ((LIFT_KEYS as readonly string[]).includes(key) ? tw(`lifts.${key as LiftKey}`) : key);
  const kgText = (value: number) => `${fmt.number(value, 1)} ${tc("units.kg")}`;
  const setText = (row: AthleteLift) =>
    row.set_kg != null && row.set_reps != null
      ? t("lifts.fromSet", { kg: fmt.number(row.set_kg, 1), reps: row.set_reps }) + (row.set_rir ? ` · ${t("lifts.rir", { count: row.set_rir })}` : "")
      : t(`lifts.sources.${row.source}`);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!valid) return;
    const payload: AthleteLiftPayload =
      mode === "max"
        ? { lift_key: lift, effective_date: date, one_rm_kg: kgValue! }
        : { lift_key: lift, effective_date: date, set_kg: kgValue!, set_reps: repsValue!, set_rir: rir.trim() === "" ? null : rirValue };
    try {
      await record.mutateAsync(payload);
      setKg("");
      setRir("");
      toast({ title: t("lifts.saved"), tone: "success" });
    } catch {
      // surfaced via record.error below
    }
  }

  const columns: DataTableColumn<AthleteLift>[] = [
    { id: "date", header: t("physiology.date"), cell: (row) => fmt.date(row.effective_date, "medium"), sortValue: (row) => row.effective_date, primary: true },
    { id: "lift", header: t("lifts.lift"), cell: (row) => liftName(row.lift_key), sortValue: (row) => row.lift_key },
    { id: "oneRm", header: t("lifts.oneRm"), cell: (row) => kgText(row.one_rm_kg), sortValue: (row) => row.one_rm_kg, align: "right" },
    { id: "how", header: t("lifts.how"), cell: setText },
    {
      id: "actions",
      header: <span className="visually-hidden">{tc("delete")}</span>,
      cell: (row) => (
        <IconButton
          size="sm"
          aria-label={t("lifts.deleteLabel", { lift: liftName(row.lift_key), date: fmt.date(row.effective_date, "medium") })}
          onClick={async (e) => {
            e.stopPropagation();
            try {
              await remove.mutateAsync(row.id);
            } catch (error) {
              toast({ title: errorMessage(error), tone: "error" });
            }
          }}
        >
          <Trash2 aria-hidden />
        </IconButton>
      ),
      align: "right",
      width: "3rem",
    },
  ];

  return (
    <Card title={t("lifts.title")} as="section">
      <p className="settings-section__description">{t("lifts.description")}</p>
      {current.length > 0 && (
        <ul className="settings-lifts">
          {current.map((row) => (
            <li key={row.lift_key}>
              <strong>{liftName(row.lift_key)}</strong> {kgText(row.one_rm_kg)}{" "}
              <span className="settings-section__description">
                {setText(row)} · {t("physiology.asOf", { date: fmt.date(row.effective_date, "medium") })}
              </span>
            </li>
          ))}
        </ul>
      )}
      <form className="settings-form" onSubmit={handleSubmit}>
        <SegmentedControl<Mode>
          aria-label={t("lifts.mode")}
          size="sm"
          value={mode}
          onChange={setMode}
          options={[
            { value: "set", label: t("lifts.modes.set") },
            { value: "max", label: t("lifts.modes.max") },
          ]}
        />
        <div className="settings-form__grid settings-form__grid--metrics">
          <Input label={t("physiology.add.date")} type="date" value={date} max={localIsoDate()} onChange={(e) => setDate(e.target.value)} required />
          <Select label={t("lifts.lift")} value={lift} onChange={(e) => setLift(e.target.value as LiftKey)}>
            {LIFT_KEYS.map((key) => (
              <option key={key} value={key}>
                {liftName(key)}
              </option>
            ))}
          </Select>
          <Input label={mode === "max" ? t("lifts.oneRm") : t("lifts.weight")} inputMode="decimal" suffix={tc("units.kg")} value={kg} onChange={(e) => setKg(e.target.value)} />
          {mode === "set" && (
            <>
              <Input
                label={t("lifts.reps")}
                type="number"
                inputMode="numeric"
                min={1}
                max={MAX_ESTIMATE_REPS}
                value={reps}
                onChange={(e) => setReps(e.target.value)}
              />
              <Input
                label={t("lifts.rirLabel")}
                type="number"
                inputMode="numeric"
                min={0}
                max={5}
                placeholder="0"
                hint={t("lifts.rirHint")}
                value={rir}
                onChange={(e) => setRir(e.target.value)}
              />
            </>
          )}
        </div>
        {mode === "set" && (
          <p className="settings-section__description" aria-live="polite">
            {estimate != null ? t("lifts.estimate", { kg: kgText(estimate) }) : t("lifts.estimateRange", { max: MAX_ESTIMATE_REPS })}
          </p>
        )}
        {record.error && (
          <p role="alert" className="settings-form__error">
            {errorMessage(record.error)}
          </p>
        )}
        <div className="settings-form__actions">
          <Button type="submit" loading={record.isPending} disabled={!valid || !date}>
            {t("lifts.submit")}
          </Button>
        </div>
      </form>
      {(lifts.data?.length ?? 0) > 0 && (
        <DataTable
          columns={columns}
          rows={lifts.data ?? []}
          getRowId={(row) => row.id}
          caption={t("lifts.history")}
          initialSort={{ columnId: "date", direction: "desc" }}
          empty={t("lifts.empty")}
          dense
        />
      )}
    </Card>
  );
}
