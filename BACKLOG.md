# Backlog

## How to use this
- Add new items under the right section, newest on top.
- When an item is done, move it to ✅ Done as a single line (title + dates); open follow-ups go to their own open item.
- Priority: 🔴 High · 🟡 Medium · 🟢 Low
- Ask Claude Code things like: "add a bug for X", "mark dark mode as done", "what's still open in features?"

---

## 🐛 Bugs

- [ ] 🟡 Production runs without off-host backups — *added 10/20 (SMTP part done 10/23: Resend)*
  - Why: backups exist only on the VPS disk (`/var/backups/apex-cycling`), so losing the server loses them.
  - Notes: OVH VPS backup option or `BACKUP_S3_*` in `.env.prod` (deploy.md "Backups and restore"). Revisit once real club data is in.

## ✨ Features

- [ ] 🟡 Running: real-device checks and follow-ups — *added 11/24 (R1–R5 shipped 11/24, synthetic FIT files only)*
  - After deploy: `python -m app.activities.cli reclassify` then `recompute-metrics` once, so earlier runs (imported as "other"/cycling) get types, graded speed, best efforts and rTSS (cadence in spm only for new imports; old streams keep per-leg cadence).
  - Checks: a Garmin/Coros/Polar/Suunto run FIT (cadence doubling, dynamics, sub-sports), a Strava and an Intervals.icu run, a running `.fit` workout on a watch, the Intervals.icu `Run` push (`% Pace`/`/km Pace` tokens), the AI coach planning a 10 km on the live model.
  - Later: manual running results (a race without a recording; the records board stays track-only), shoe mileage, a running power curve, the GAP line on the pace chart.

- [ ] 🟡 AI coach rework: live check and follow-ups — *added 11/25 (code shipped 11/25)*
  - Live check with `try-turn` on the test athlete: a track sprinter with gym (peak power) and a runner (injury prevention); compare with the Mistral baseline plan (inline + progressive workouts, % 1RM/kg/RIR, a test when lifts are missing, no truncation).
  - Later: "log the weights used" from a done gym plan (writes estimated 1RMs per exercise, so the next weeks move from RIR to kg); `exercise_category` in the `.fit`; gym presets with loads; a Garmin check of the reps/weight steps.

- [ ] 🟡 AI coach: remaining live follow-ups — *added 11/12 (live checks done 11/18–11/26, see Done)*
  - The replan left the next week's outline label "semaine allégée" (a deload) right after the return from a break (`outline: []`): the replan prompt could ask to revisit the outline weeks it affects.
  - It swapped the 12/03 pursuit-pace 3 × 2 km for 2 × standing 500 m (the missed 11/24 content), dropping the week's only longer track effort — watch whether replans keep each session's purpose.
  - Streaming not yet checked through prod Caddy (`encode zstd gzip` should flush SSE).
  - Ideas not chosen for v1: a daily readiness check-in, post-session debriefs.

- [ ] 🟡 W8 step placement on real rides — *added 11/11 (other Sprint W device checks done 11/18)*
  - A real ERG trainer ride and a real road ride (pauses inside a block, loosely followed recoveries).

- [~] 🔴 A1 Sqorz polls re-normalize the whole history every time — *added 10/22; skip-when-unchanged done 10/22 (migration 0016, `NORMALIZER_VERSION`, "Sync now" forces); still open: retention and bulk lap upserts*
  - Why: whenever the payload changes, the normalizer re-reads the full history at several round trips per lap and recomputes records; `ingestion_runs`/`raw_snapshots` grow forever.
  - **Retention policy not decided, no code yet.** Nothing prunes `ingestion_runs`/`raw_snapshots`. Constraints: always keep the newest snapshot per `external_ref` (baseline for the hash comparison), pruning runs shortens the Import page's sync history, and the job belongs in the worker (`runner.py`). E.g. keep the newest few snapshots per transponder and runs for 90 days.
  - **Bulk lap upserts**: the per-lap loop in `normalizer.py` (`for lap_payload in member.get("trainingLaps")`) does its own queries per lap.
  - **A changed payload still re-reads the whole history**: decide whether to normalize only new/changed sessions or accept it.
  - **No success criterion**: add a target (e.g. a query-count test on a fixture with a typical history).
  - **Priority**: the main fix is in; consider dropping to 🟡 or splitting retention and bulk upserts into two entries.
- [ ] 🔴 A2 Alerting when the worker or syncs fail — *added 10/22*
  - Why: failures only reach the logs and `/admin` (and the athlete's bell, B3); no backoff or failure count per connection; `restart: unless-stopped` never restarts an *unhealthy* worker.
  - Notes: consecutive-failure count + backoff, email/ntfy to platform admins, "sync stalled" (no successful run for a day), healthcheck-driven restart, external uptime monitor on `/api/health`.
- [~] 🟡 A5 Slow read paths — *added 10/22; training-load horizon, goals CdA, dashboard batching and Home session range done 10/23; Log, session pickers and session prev/next done 11/12*
  - Open: per-athlete `training_load` and records board on the coach dashboard (and the squad ranking); insights load every lap of the athlete on each read.
  - Still no success criterion: a query-count or payload-size test on a typical history would say when this is done.
- [ ] 🟡 Validate imports and estimates against real data — *added 10/26 (collected from T7.2–T8.1, C4)*
  - A real Garmin/Wahoo FIT file (parsers only checked against a hand-written encoder); a real Intervals.icu key; a live Strava app (`STRAVA_CLIENT_ID/SECRET`); the aero fit and clock-offset estimate on a real power recording; sprint launch/top speed on a real standing-start session; Web Push against a real push service.
- [ ] 🟢 Follow-ups from shipped features — *added 10/26 (collected from the done items)*
  - Activities: Strava brand assets / "Connect with Strava" button (needed before Strava approves more than one athlete); activity-edit audit log; a steady-pace session's clock offset stays 0 until set by hand.
  - Notifications: coaches aren't told about their athletes' records or missed plans; no retry for a failed email/push (marked delivered either way).
  - Insights: manual results don't count.
  - Compare: no session-level view; no entry point from the Log or session header; not checked in a browser (nor Sprint C/D in general).
  - Pacing: deviation from a pursuit schedule on the effort card.
  - Planned vs actual: an effort holding several reps isn't split.
  - Squad: no sex/category filter.
  - Seasons: races not on the Log calendar; ICS has no time of day; a race isn't linked to its session beyond "same day"; coaches can't open the calendar link.
  - CP isn't used for zones or the goal prediction.
  - Leaderboard: needs the club linked to a sqorz facility (platform-admin task today); a W/kg board would have to stay Strava-free.
- [ ] 🟢 Smaller suggestions — *added 10/22*
  - Pursuit board: works offline cold (precache inputs), landscape allowed (manifest locks portrait), vibrate on tap, confirm Reset/undo.
  - Wellness check-in (sleep, soreness, optional HRV) next to RPE; conditions-adjusted times (air density, weather for outdoor tracks).
  - Chart data-table fallbacks for screen readers (LapChart, CurveChart, RecordTimeline, Progress); a real 404 page; Import/Progress reachable from the phone tabs.

- [ ] 🟡 Refactoring of backend — *added 7/28*
  - Why: Backend business logic is tightly coupled to the database layer, which makes maintenance and testing difficult.
  - Notes: manual dependency injection, repository pattern and DTOs. Sqorz client+service (step 1) and the Intervals/Strava sync are done in that shape; next is `ingestion/sqorz/normalizer.py` (step 2).

- [ ] 🟢 Same-named tracks on the records board — *added 10/19*
  - Why: sqorz re-creates a track under new ids (the LS-03407 export has two "Tour complet"), so pickers and the board can list the same place twice, and records don't carry over between the copies.
  - Notes: needs a way to merge tracks (track settings is the natural home); distinct ids are kept apart on purpose until then.

## 🗺️ Deferred to v2+

- [ ] 🟢 Plan templates — *added 11/18*
  - Notes: save a training plan's phases/weekly structure and re-apply it shifted to a new goal date (useful for coaches with several athletes). Proposed with training plans, not built.

- [ ] 🟢 Celery/Redis for background jobs — *added 7/23*
  - Notes: only if APScheduler's simplicity stops being enough.

- [ ] 🟢 TimescaleDB — *added 7/23*
  - Notes: only if plain-Postgres progression queries get slow.

## ✅ Done

- [x] Intervals.icu imports every activity type (Strava-sourced still impossible), new types swimming/hiking/skiing/rowing/climbing/mountaineering, hrTSS for powerless activities (gym: RPE first), migration 0039 rescans the history — *added 11/27, done 11/27*
- [x] Gym holds: `hold_s` seconds per set instead of reps (replan follow-up) — *added 11/26, done 11/26*
- [x] AI coach live checks: model/tool calls/cost (11/18), intake end to end + its four follow-ups (11/18), weekly report from the worker (11/18), streaming SSE (11/18), missed-session replan with Claude (11/26) — *added 11/12, done 11/26*
- [x] AI coach rework: inline progressive workouts, sport-split prompt, gym loads (% 1RM/kg/RIR), 1RMs (migration 0037), plan strength goals, `try-turn` CLI — *added 11/25, done 11/25*
- [x] Running support R1–R5: types & import (0032), running metrics (0033), running workouts (0034), running goals & AI coach (0035), frontend — *added 11/24, done 11/24*
- [x] Running and trail running activity types — *added 11/17, done 11/24 (part of running support)*
- [x] UI reorganization: five hubs, phone sub-tabs, Home as "Today", "My sports" gating (migration 0030) — *added 11/19, done 11/19*
- [x] Training plans per sport with phases, outline and progress (migration 0027 moves the AI program) — *added 11/18, done 11/18*
- [x] Sprint W device checks W2–W7 (presets review, .fit/.zwo/.erg/.mrc, Intervals.icu push, card print, phone UI) — *added 11/11, done 11/18*
- [x] Activity types: cycling / track / indoor / strength / other, type filter and weekly load by type (migration 0026) — *added 11/17, done 11/17*
- [x] Sprint AI — AI coach on Mistral: access/consent/cap, intake, chat proposals, weekly reports, replan, coach tab (migration 0025) — *added 11/12, done 11/12*
- [x] Training-plan recommendations — *added 7/23, resolved 11/12 (AI coach + training plans)*
- [x] Sprint W — Workout builder & library W1–W8 (migrations 0020–0023) — *added 10/30, done 11/11*
- [x] Sync log showed a handed-on transponder's polls to its previous athlete (migration 0024) — *added 11/11, fixed 11/11*
- [x] Coaching rework: per-athlete summary + read-only coach view, coaches limited to comments and plans — *added 10/30, done 10/30*
- [x] D3 CP/W′ and FTP suggestion from the power curve — *added 10/22, done 10/23*
- [x] D2 Seasons, competitions, ICS calendar feed (migration 0019) — *added 10/22, done 10/23*
- [x] D1 Coach dashboard v2 (form, plan compliance, goal, next race) + squad ranking — *added 10/22, done 10/23*
- [x] C4 Sprint metrics from segment times (top speed, launch) — *added 10/22, done 10/23*
- [x] C3 Planned vs actual per planned effort — *added 10/22, done 10/23*
- [x] C2 Pacing analysis per effort — *added 10/22, done 10/23*
- [x] C1 Compare sessions and efforts (`/compare`) — *added 10/22, done 10/23*
- [x] B4 First-run checklist — *added 10/22, done 10/23*
- [x] B3 Notifications: bell, Web Push, email (migration 0018) — *added 10/22, done 10/23*
- [x] B2 Share card for a PR or effort — *added 10/22, done 10/23*
- [x] B1 Session insights & PR moments — *added 10/22, done 10/23*
- [x] Email notifications for coaching — *added 10/19, done 10/23 (part of B3)*
- [x] Coach dashboard "form" is recent load only — *added 10/19, resolved 10/23 (D1)*
- [x] Production SMTP (Resend) — *added 10/20, done 10/23*
- [x] A4 Lazy-loaded routes + 60 s query `staleTime` — *added 10/22, done 10/22*
- [x] A3 Missing composite indexes (migration 0017) — *added 10/22, done 10/22*
- [x] Aero fit accepts a non-positive CdA on the fixed-Crr path — *added 10/22, fixed 10/22*
- [x] Roster API doesn't return the UCI category — *added 10/19, resolved 10/22*
- [x] One club per athlete profile (migration 0015, `athlete_clubs`) — *added 10/19, resolved 10/22*
- [x] Long lap tables on phones — *added 10/19, resolved 10/22*
- [x] Frontend test suite times out under CPU load — *added 10/20, fixed 10/21*
- [x] Phase 9 — Equipment, goals, engagement (T9.1–T9.4) — *done 10/20*
- [x] Phase 8 — Aero lab (T8.1–T8.3) — *done 10/20*
- [x] Phase 7 — External activities (T7.1–T7.7) — *done 10/20*
- [x] Phase 6 — Performance tools (T6.1–T6.2) — *done 10/20*
- [x] Phase 5 — Production on OVH VPS (T5.1–T5.5) — *done 10/20*
- [x] Prod Let's Encrypt issuance verified against a real domain — *added 7/27, resolved 10/20 (T5.5)*
- [x] Phase 4 — Clubs & coaching (T4.1–T4.4) — *done 10/19*
- [x] Phase 3 — Track analytics (T3.1–T3.7) — *done 10/19*
- [x] Phase 2 — Athlete profile & account (T2.1–T2.3) — *done 10/19*
- [x] Phase 1 — Design system & app shell (T1.1–T1.7) — *done 10/19*
- [x] Phase 0 — Foundation (T0.1–T0.4) — *done 10/19*
- [x] M4b — Roster management + coach dashboard — *added 7/23, resolved 10/19 (Phase 4)*
- [x] Fuller `.env`-based config for dev compose — *added 7/23, resolved 10/19 (T0.4)*
- [x] Multi-lap custom-distance metric — *added 7/24, resolved 10/19 (T3.2)*
- [x] Click action for track-diagram checkpoint flags — *added 7/24, resolved 10/19 (T3.6)*
- [x] Validate the sqorz response schema — *added 7/23, resolved 7/29*
- [x] Dev Postgres volume orphaned by the Track Trainer → ApexCycling rename — *added 7/27, resolved 7/29*
- [x] "Keep me logged in" login option — *added 7/23, resolved 7/29*
- [x] Rename project from Track Trainer to ApexCycling — *done 7/27*
- [x] Post-M3 schema change — per-athlete private training data copies — *done 7/24*
- [x] Track sensor schema + SVG track diagram + dashboard sidebar shell — *done 7/24*
- [x] M1–M5 — Auth/tenancy, sqorz ingestion + worker, normalization, SPA charts, prod images/Caddy/CI — *done 7/23*

---

## Item template (copy when adding new)

- [ ] 🟡 Title — *added MM/DD*
  - Details / repro / notes
