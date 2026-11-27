import { CalendarClock, CalendarDays, CalendarPlus, ChevronLeft, ChevronRight, CloudDownload, Flag, HeartPulse, Sparkles, Zap } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, Button, ButtonLink, Card, EmptyState, IconButton, PageHeader, SegmentedControl, SkeletonGroup } from "../components/ui";
import { filterLogItems, parseTypeFilter, toggleType, typeFilterParam, typeIcon, typeOfLogItem } from "../features/activities/activityTypes";
import { localDay, mpsToKmh } from "../features/activities/format";
import { groupItemsByMonth, mergeLog, monthCalendar, parseWeekParam, shiftDay, upcomingThisWeek, weekCalendar, weekStart, type CalendarDay, type LogItem } from "../features/activities/logItems";
import { LogTypeFilter } from "../features/activities/LogTypeFilter";
import { toggleSport } from "../features/activities/logFilter";
import { TypeBadge } from "../features/activities/TypeBadge";
import type { Activity } from "../features/activities/types";
import { useLogDays, useLogList } from "../features/activities/useLog";
import { useAthletePath, useCanEdit } from "../features/athletes/athleteScope";
import { useActiveAthlete } from "../features/athletes/useActiveAthlete";
import { useMySports } from "../features/sports/useMySports";
import { PlanDetailDialog } from "../features/plan/PlanDetailDialog";
import { PlanDialog } from "../features/plan/PlanDialog";
import { usePlannedSessions } from "../features/plan/usePlan";
import type { PlannedSession } from "../features/plan/types";
import { lengthText } from "../features/workouts/profile";
import { localIsoDate, parseLocalDate } from "../i18n/format";
import { useFormat } from "../i18n/useFormat";
import "./LogPage.css";

type View = "list" | "calendar";
type Span = "month" | "week";

const MONTH_PARAM = /^(\d{4})-(0[1-9]|1[0-2])$/;

function itemKey(item: LogItem): string {
  return item.kind === "session" ? `s-${item.session.external_event_id}` : `a-${item.activity.id}`;
}

function itemHref(item: LogItem): string {
  return item.kind === "session" ? `/sessions/${item.session.external_event_id}` : `/activities/${item.activity.id}`;
}

export function LogPage() {
  const { t } = useTranslation(["training", "activities", "shell", "common", "plan"]);
  const fmt = useFormat();
  const athlete = useActiveAthlete();
  const athleteId = athlete.data?.id ?? "";
  const path = useAthletePath();
  const canEdit = useCanEdit();
  const { sports } = useMySports();
  const plans = usePlannedSessions(athleteId);
  const [planOpen, setPlanOpen] = useState<PlannedSession | null>(null);
  const [planning, setPlanning] = useState(false);
  const [params, setParams] = useSearchParams();
  const view: View = params.get("view") === "calendar" ? "calendar" : "list";

  // Week by default; a bare `?month=` (older links) still opens that month.
  const spanParam = params.get("span");
  const span: Span = spanParam === "month" || (spanParam !== "week" && params.has("month")) ? "month" : "week";

  const today = new Date();
  const todayKey = localIsoDate();
  const requested = MONTH_PARAM.exec(params.get("month") ?? "");
  const year = requested ? Number(requested[1]) : today.getFullYear();
  const monthIndex = requested ? Number(requested[2]) - 1 : today.getMonth();
  const monday = parseWeekParam(params.get("week")) ?? weekStart(todayKey);
  const gridWeeks: CalendarDay[][] = span === "week" ? weekCalendar(monday, []) : monthCalendar(year, monthIndex, []);

  // The list loads a few months at a time; the calendar only the days of its grid.
  const list = useLogList(athleteId, view === "list");
  const grid = useLogDays(athleteId, gridWeeks, view === "calendar");
  const shown = view === "list" ? list : grid;
  const shownTypes = parseTypeFilter(params.get("types"));
  const items = filterLogItems(mergeLog(shown.sessions, shown.activities), shownTypes);
  const loading = athlete.isLoading || (view === "list" && list.isLoading);
  const failed = athlete.isError || shown.isError;
  const monthFormat = new Intl.DateTimeFormat(fmt.locale, { month: "long", year: "numeric" });

  function update(next: Record<string, string | null>) {
    const copy = new URLSearchParams(params);
    for (const [key, value] of Object.entries(next)) {
      if (value === null) copy.delete(key);
      else copy.set(key, value);
    }
    setParams(copy, { replace: true });
  }

  function goToMonth(delta: number) {
    const target = new Date(year, monthIndex + delta, 1);
    update({ month: `${target.getFullYear()}-${String(target.getMonth() + 1).padStart(2, "0")}` });
  }

  function go(delta: number) {
    if (span === "week") update({ week: shiftDay(monday, 7 * delta) });
    else goToMonth(delta);
  }

  /** Switching keeps the period in view: a week opens on the month's first week (this week in the current month), a month on the week's Thursday. */
  function switchSpan(next: Span) {
    if (next === "week") {
      const first = `${year}-${String(monthIndex + 1).padStart(2, "0")}-01`;
      const inCurrentMonth = year === today.getFullYear() && monthIndex === today.getMonth();
      update({ span: null, month: null, week: inCurrentMonth ? null : weekStart(first) });
    } else {
      const thursday = shiftDay(monday, 3);
      update({ span: "month", week: null, month: thursday.slice(0, 7) === todayKey.slice(0, 7) ? null : thursday.slice(0, 7) });
    }
  }

  const sunday = shiftDay(monday, 6);
  const periodTitle =
    span === "week"
      ? new Intl.DateTimeFormat(fmt.locale, { day: "numeric", month: "short", year: "numeric" }).formatRange(parseLocalDate(monday), parseLocalDate(sunday))
      : monthFormat.format(new Date(year, monthIndex, 1));
  const thisWeek = upcomingThisWeek(plans.data ?? [], todayKey);

  return (
    <>
      <PageHeader
        title={t("log.title")}
        actions={
          <>
            <SegmentedControl<View>
              aria-label={t("activities:log.viewLabel")}
              value={view}
              onChange={(next) => update({ view: next === "list" ? null : next })}
              options={[
                { value: "list", label: t("activities:log.views.list") },
                { value: "calendar", label: t("activities:log.views.calendar") },
              ]}
            />
            <Button variant="secondary" icon={<CalendarPlus aria-hidden />} onClick={() => setPlanning(true)} disabled={athleteId === ""}>
              {t("plan:add")}
            </Button>
            {canEdit && (
              <ButtonLink to="/import" variant="secondary" icon={<CloudDownload aria-hidden />}>
                {t("shell:nav.import")}
              </ButtonLink>
            )}
          </>
        }
      />
      {planning && <PlanDialog key="new" athleteId={athleteId} date={localIsoDate()} plan={null} onClose={() => setPlanning(false)} />}
      {planOpen && <PlanDetailDialog key={planOpen.id} athleteId={athleteId} plan={plans.data?.find((p) => p.id === planOpen.id) ?? planOpen} onClose={() => setPlanOpen(null)} />}

      <LogTypeFilter
        sports={sports}
        shown={shownTypes}
        onChange={() => update({ types: null })}
        onToggleSport={(sport) => update({ types: typeFilterParam(toggleSport(shownTypes, sport)) })}
        onToggleType={(type) => update({ types: typeFilterParam(toggleType(shownTypes, type)) })}
      />

      {loading && <SkeletonGroup lines={6} />}
      {failed && <p role="alert">{t("log.loadError")}</p>}

      {!loading && view === "list" && items.length === 0 && !failed && (
        <EmptyState
          icon={<CalendarDays aria-hidden />}
          title={t("log.emptyTitle")}
          description={t("log.emptyDescription")}
          action={canEdit && <ButtonLink to="/import">{t("log.emptyAction")}</ButtonLink>}
        />
      )}

      {!loading && !failed && view === "list" && thisWeek.length > 0 && (
        <section className="log__month log__week-plans" aria-labelledby="log-week-plans">
          <h2 id="log-week-plans" className="log__month-title eyebrow">{t("activities:log.thisWeek")}</h2>
          <Card padding="flush">
            <ul className="log__list">
              {thisWeek.map((plan, index) => (
                <li key={plan.id}>
                  <button type="button" className="log__row log__row--plan" onClick={() => setPlanOpen(plan)}>
                    <DateBlock date={parseLocalDate(plan.planned_date)} />
                    <span className="log__main">
                      <span className="log__name">
                        {plan.created_by_ai && <Sparkles className="log-calendar__chip-ai" aria-label={t("plan:byAi")} />}
                        {plan.title}
                      </span>
                      <span className="log__tracks">
                        <Badge tone={index === 0 ? "accent" : "neutral"} icon={<CalendarClock aria-hidden />}>
                          {index === 0 ? t("activities:log.nextPlanned") : t("plan:status.planned")}
                        </Badge>
                        {plan.planned_date === todayKey && <Badge tone="highlight">{t("activities:log.today")}</Badge>}
                      </span>
                    </span>
                    {plan.workout_estimate && plan.workout_estimate.duration_s > 0 && <span className="log__laps">{lengthText(plan.workout_estimate.duration_s)}</span>}
                    <ChevronRight className="log__chevron" aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        </section>
      )}

      {items.length > 0 && view === "list" && (
        <div className="log">
          {groupItemsByMonth(items).map((group) => (
            <section key={group.month} className="log__month">
              <h2 className="log__month-title eyebrow">{monthFormat.format(parseLocalDate(`${group.month}-01`))}</h2>
              <Card padding="flush">
                <ul className="log__list">
                  {group.items.map((item) => (
                    <li key={itemKey(item)}>
                      <Link to={path(itemHref(item))} className={`log__row type-${typeOfLogItem(item)}`}>
                        <LogRow item={item} />
                        <ChevronRight className="log__chevron" aria-hidden />
                      </Link>
                    </li>
                  ))}
                </ul>
              </Card>
            </section>
          ))}
          {list.hasMore && (
            <Button variant="secondary" className="log__more" loading={list.loadingMore} onClick={list.loadMore}>
              {t("activities:log.loadOlder")}
            </Button>
          )}
        </div>
      )}

      {!loading && !failed && view === "calendar" && (
        <section className={`log-calendar log-calendar--${span}`} aria-label={periodTitle}>
          <div className="log-calendar__nav">
            <IconButton aria-label={t(span === "week" ? "activities:log.previousWeek" : "activities:log.previousMonth")} onClick={() => go(-1)}>
              <ChevronLeft aria-hidden />
            </IconButton>
            <h2 className="log-calendar__title">{periodTitle}</h2>
            <IconButton aria-label={t(span === "week" ? "activities:log.nextWeek" : "activities:log.nextMonth")} onClick={() => go(1)}>
              <ChevronRight aria-hidden />
            </IconButton>
            <Button variant="ghost" size="sm" onClick={() => update({ month: null, week: null })}>
              {t("activities:log.today")}
            </Button>
            <span className="log-calendar__span">
            <SegmentedControl<Span>
              size="sm"
              aria-label={t("activities:log.spanLabel")}
              value={span}
              onChange={switchSpan}
              options={[
                { value: "week", label: t("activities:log.spans.week") },
                { value: "month", label: t("activities:log.spans.month") },
              ]}
            />
            </span>
          </div>
          <Calendar
            weeks={span === "week" ? weekCalendar(monday, items) : monthCalendar(year, monthIndex, items)}
            empty={t(span === "week" ? "activities:log.nothingThisWeek" : "activities:log.nothingThisMonth")}
            plans={plans.data ?? []}
            onOpenPlan={setPlanOpen}
          />
        </section>
      )}
    </>
  );
}

function LogRow({ item }: { item: LogItem }) {
  const { t } = useTranslation(["training", "activities"]);
  const fmt = useFormat();

  if (item.kind === "session") {
    const date = parseLocalDate(item.session.event_date);
    const recorded = recordedWith(item.activities);
    return (
      <>
        <DateBlock date={date} />
        <span className="log__main">
          <span className="log__name">{item.session.event_name}</span>
          <span className="log__tracks">
            {item.session.is_race && (
              <Badge tone="highlight" icon={<Flag aria-hidden />}>
                {t("log.race")}
              </Badge>
            )}
            {item.session.track_names.map((name) => (
              <Badge key={name}>{name}</Badge>
            ))}
            {recorded === "power" && (
              <Badge tone="accent" icon={<Zap aria-hidden />}>
                {t("activities:log.withPower")}
              </Badge>
            )}
            {recorded === "heartRate" && (
              <Badge tone="accent" icon={<HeartPulse aria-hidden />}>
                {t("activities:log.withHeartRate")}
              </Badge>
            )}
          </span>
        </span>
        <span className="log__laps">{t("log.laps", { count: item.session.lap_count })}</span>
      </>
    );
  }

  const { activity } = item;
  const date = new Date(activity.start_time);
  const speed = mpsToKmh(activity.avg_speed_mps);
  return (
    <>
      <DateBlock date={date} />
      <span className="log__main">
        <span className="log__name">{activity.name ?? t(`activities:types.${activity.activity_type}.untitled`, { date: fmt.date(date, "medium") })}</span>
        <span className="log__tracks">
          <TypeBadge type={activity.activity_type} short />
          <Badge>{t(`activities:sources.${activity.source}`)}</Badge>
          {activity.has_power && (
            <Badge tone="accent" icon={<Zap aria-hidden />}>
              {fmt.number(activity.avg_power_w, 0)} W
            </Badge>
          )}
        </span>
      </span>
      <span className="log__laps">
        {fmt.duration(activity.elapsed_s)}
        {activity.distance_m ? ` · ${t("activities:log.km", { distance: fmt.number(activity.distance_m / 1000, 1) })}` : ""}
        {speed ? ` · ${fmt.number(speed, 1)} km/h` : ""}
      </span>
    </>
  );
}

function DateBlock({ date }: { date: Date }) {
  const fmt = useFormat();
  return (
    <span className="log__date">
      <span className="log__day">{date.getDate()}</span>
      <span className="log__weekday">{new Intl.DateTimeFormat(fmt.locale, { weekday: "short" }).format(date)}</span>
    </span>
  );
}

function Calendar({ weeks, empty, plans, onOpenPlan }: { weeks: CalendarDay[][]; empty: string; plans: PlannedSession[]; onOpenPlan: (plan: PlannedSession) => void }) {
  const path = useAthletePath();
  const { t } = useTranslation(["activities", "plan"]);
  const fmt = useFormat();
  const todayKey = localDay(new Date().toISOString());
  // Monday-first weekday names from any Monday.
  const weekdays = Array.from({ length: 7 }, (_, i) =>
    new Intl.DateTimeFormat(fmt.locale, { weekday: "short" }).format(new Date(2024, 0, 1 + i)),
  );
  const plansByDay = new Map<string, PlannedSession[]>();
  for (const plan of plans) plansByDay.set(plan.planned_date, [...(plansByDay.get(plan.planned_date) ?? []), plan]);
  const inMonth = weeks.flat().some((day) => day.inMonth && (day.items.length > 0 || plansByDay.has(day.day)));

  return (
    <Card padding="flush">
      <div className="log-calendar__grid" role="grid">
        {weekdays.map((name) => (
          <div key={name} className="log-calendar__weekday" role="columnheader">
            {name}
          </div>
        ))}
        {weeks.flat().map((day) => (
          <div
            key={day.day}
            role="gridcell"
            className={[
              "log-calendar__day",
              !day.inMonth && "log-calendar__day--outside",
              day.day === todayKey && "log-calendar__day--today",
            ]
              .filter(Boolean)
              .join(" ")}
          >
            <span className="log-calendar__number">
              <span className="log-calendar__inline-weekday">{weekdays[(parseLocalDate(day.day).getDay() + 6) % 7]} </span>
              {Number(day.day.slice(8))}
            </span>
            <ul className="log-calendar__items">
              {day.items.map((item) => {
                const name = item.kind === "session" ? item.session.event_name : (item.activity.name ?? t(`activities:types.${item.activity.activity_type}.short`));
                const type = typeOfLogItem(item);
                const TypeIcon = typeIcon(type);
                // A session carrying a recording says so, since the recording has no chip of its own.
                const recorded = item.kind === "session" ? recordedWith(item.activities) : null;
                return (
                  <li key={itemKey(item)}>
                    <Link
                      to={path(itemHref(item))}
                      className={`log-calendar__chip log-calendar__chip--typed type-${type}`}
                      title={[name, t(`activities:types.${type}.name`), recorded && t(recorded === "power" ? "activities:log.withPower" : "activities:log.withHeartRate")].filter(Boolean).join(" · ")}
                    >
                      {item.kind === "activity" && <TypeIcon className="log-calendar__chip-icon" aria-hidden />}
                      {recorded === "power" && <Zap className="log-calendar__chip-icon" aria-hidden />}
                      {recorded === "heartRate" && <HeartPulse className="log-calendar__chip-icon" aria-hidden />}
                      <span className="log-calendar__chip-text">{name}</span>
                    </Link>
                  </li>
                );
              })}
              {(plansByDay.get(day.day) ?? []).map((plan) => (
                <li key={plan.id}>
                  <button
                    type="button"
                    className={`log-calendar__chip log-calendar__chip--plan log-calendar__chip--plan-${plan.status}`}
                    title={t("plan:chip", { title: plan.title })}
                    onClick={() => onOpenPlan(plan)}
                  >
                    {plan.created_by_ai && <Sparkles className="log-calendar__chip-ai" aria-label={t("plan:byAi")} />}
                    <span className="log-calendar__chip-text">{plan.title}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      {!inMonth && <p className="log-calendar__empty ui-card__hint">{empty}</p>}
    </Card>
  );
}

/** What a session's linked recordings add, for its badge or calendar icon. */
function recordedWith(activities: Activity[]): "power" | "heartRate" | null {
  if (activities.some((a) => a.has_power)) return "power";
  if (activities.some((a) => a.has_heart_rate)) return "heartRate";
  return null;
}
