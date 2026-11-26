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

- [~] 🟡 Running support everywhere (import, metrics, workouts, plans, goals, AI coach, UI) — *added 11/24, R1–R5 done 11/24; real-device checks open*
  - [x] R1 Types & import — *done 11/24*: `running` / `trail_running` / `treadmill` (two-step `classify`: family, then sub-sport, so a Zwift run is a treadmill run, not an indoor ride), runs kept by the Intervals.icu and Strava syncs, cadence in steps/min (`parsers/base.steps_per_minute`: per-leg cadence doubled, FIT `fractional_cadence`, TCX `RunCadence`), running dynamics channels (stride length, vertical oscillation, ground contact, vertical ratio; migration 0032), `running` in `ATHLETE_SPORTS` / `PLAN_SPORTS` and the frontend type/sport registries.
  - [x] R2 Running metrics — *done 11/24*: GAP/NGP (Minetti), threshold pace + LTHR on `AthleteMetric`, rTSS/hrTSS (a run's power never scored against the cycling FTP), Friel pace zones + LTHR heart-rate zones, best efforts 400 m → marathon, `/pace-curve`, `/running-profile` (critical speed, threshold suggestion, Riegel predictions); migration 0033. Existing runs need `python -m app.activities.cli recompute-metrics` once after deploy (and `reclassify` for old FIT uploads).
  - [x] R3 Running workouts (backend) — *done 11/24*: `Workout.sport` + `PlannedSession.sport` (0034), pace (% threshold speed or s/km) and heart-rate targets, sport rules, pace-aware estimates/rTSS, 12 running presets, .fit sport 1 with speed/HR targets (trainer formats refused), Intervals.icu `Run` with `% Pace`/`/km Pace`/`% LTHR` tokens, pace & HR step compliance placed on the speed trace. Not checked on a real watch or Intervals.icu account.
  - [x] R4 Running goals & AI coach (backend) — *done 11/24*: `run_<distance>` goals without a start (0035) measured on best efforts with a Riegel prediction, running plans with running goals, running races from the AI become goals; AI coach running rules (only for runners), thresholds/running profile/pace in the brief, `get_running_profile`, sport filter on `list_workouts`, run-vs-ride checks on proposals. Not checked against the live model. Manual running results (a race typed in without a recording) not done — the records board stays track-only.
  - [x] R5 Frontend — *done 11/24*: running types/sport, pace/GAP/rTSS tiles, pace chart + running dynamics, pace and LTHR zones, best efforts, `/running` page (best efforts vs period, CS, threshold suggestion, predictions), Home "Running this week", threshold pace + LTHR in Settings, workout editor (sport, pace/HR targets), library filter, .fit-only downloads for runs, plan results by pace, running goals/races/plans, AI coach running profile fields, sport-aware first-run checklist. Checked on an isolated stack with a synthetic hilly interval run (FIT, dynamics).
  - [ ] Real-device checks: a Garmin/Coros/Polar/Suunto run FIT (cadence doubling, dynamics, sub-sports), a Strava and an Intervals.icu run, a running `.fit` workout on a watch, the Intervals.icu `Run` push (`% Pace`/`/km Pace` tokens), the AI coach planning a 10 km on the live model.
  - [ ] Later: manual running results (a race without a recording), shoe mileage, a running power curve; the GAP line on the pace chart.
  - After deploy: `python -m app.activities.cli reclassify` then `recompute-metrics` once, so earlier runs (imported as "other"/cycling) get types, cadence in spm is only for new imports (old streams keep per-leg cadence), graded speed, best efforts and rTSS.
  - Not checked against a real Garmin/Coros/Strava/Intervals.icu run (synthetic FIT files only).

- [~] 🟡 AI coach rework: tailored workouts, sport-split prompt, structured gym loads — *added 11/25, code done 11/25; live check open*
  - [x] Prompt: the AI writes each session's workout (library/presets as references only) with explicit week-to-week progression; per-sport blocks (track / road (new) / running / strength) picked by `context.prompt_sports`; strength by goal and by sport; test sessions only when FTP / threshold / 1RM are missing or > 12–16 weeks old and the training gives no estimate; intake details 2 weeks inline.
  - [x] Gym steps: lift, sets, reps, per side, load (% 1RM / kg / RIR — never RPE), rest, tempo; estimate from the load; cues, Intervals.icu text, `.fit` reps + weight steps; editor, step list, card.
  - [x] 1RMs (`athlete_lifts`, migration 0037): tested, told to the AI, or estimated from a logged set (Epley); Settings › Physiology "Gym lifts". Plans' `strength_goals` (14 goals, ≤ 3 by priority) on the plan form and in AI proposals.
  - [x] `python -m app.coach_ai.cli try-turn` — runs turns against the live model and rolls everything back.
  - [ ] Live check with `try-turn` on the test athlete: a track sprinter with gym (peak power) and a runner (injury prevention); compare with the Mistral baseline plan (inline + progressive workouts, % 1RM/kg/RIR, a test when lifts are missing, no truncation).
  - [ ] Later: "log the weights used" from a done gym plan (writes estimated 1RMs per exercise, so the next weeks move from RIR to kg); `exercise_category` in the `.fit`; gym presets with loads; a Garmin check of the reps/weight steps.

- [ ] 🟡 AI coach: checks against the live Mistral API — *added 11/12 (Sprint AI shipped the same day, scripted model only)*
  - [x] Model id, function calling, French « vous », cost per turn — *checked 11/18*: `mistral-large-4` (= `-latest`), parallel tool calls and `save_profile` well-formed, brief ≈ 3k tokens. It reasons: at the default effort `high` an intake plan took 13 min / $0.18 (4 proposals cut off at 8000 tokens); with `reasoning_effort=medium`, a 300 s timeout without read-timeout retries, a cut-off notice and prompt tweaks it took 2 min 51 s / $0.03, one valid proposal. The proposal call alone is still ~140 s → streaming matters.
  - [x] Intake end to end on the test account — *checked 11/18 through the API* (Intervals.icu push not part of it: the test account has no connection): 4 questions, `save_profile` complete in one call, 12-week program (3 weeks detailed, 18 sessions mostly presets, light weeks 3/6/9, dates/weekdays right), turns of 42 s and 125 s, Accept → 18 `created_by_ai` plans + the outline in `AiCoachProfile.program`. Follow-ups it showed, all fixed 11/18 (`5c2181d`, `f53059b`; rechecked live: honest 14 % gap + 1:15–1:16 intermediate target, race set, outline to the race, a new program replaces the previous one's 18 upcoming sessions):
    - [x] `proposals.check` doesn't warn on a session over `max_weekday_minutes` / `max_weekend_minutes` (two 92–93 min track Tuesdays against 90).
    - [x] The outline stopped at the week before the race (ends the week of 02-08 for a 02-20 race): check/warn that it reaches the goal date.
    - [x] The model called 1:20.9 → sub-1:10 in 12 weeks "ambitieux mais cohérent": the prompt should ask it to judge a target's realism from the records and say so.
    - [x] The intake's goal and race date stay text: offer to create the `Goal`/`Competition` (so the season page and taper follow) on Accept.
  - [x] Weekly report from the worker — *checked 11/18* (test athlete's approval moved back to 11/01 so the 11/09–11/15 report was due): written at the next 15-min round, 7 calls, 1½ min, ~$0.04, `ai_report` notification delivered (bell only in dev, no SMTP/VAPID). Honest about an empty week, focus tied to the accepted program and the race. It said "7 days" without training when it had been 63: the brief now carries `last_training` and the prompt asks for a gradual return after a break.
  - [x] Replan from the worker on missed sessions — *checked 11/26 with Claude (`claude-sonnet-5-5`)* on the test athlete (consent moved to anthropic, `last_report_at` backdated past the overdue 11/16–22 report, which ran first and is fine): 3 missed sessions (11/23–25) + 141 planned vs 0 TSS, one `propose_changes` call, 26 s, ~30k in / 4k out. Skips the missed ones without cramming them (71 days off), keeps today/tomorrow, eases the next 7 (long rides 150 → 95/105 min, gym 2 × 8–10 @ 3–4 RIR, VO₂max 4 × 3 min), says when to build back up; `ai_proposal` notification delivered. Nothing to tune in `MAX_TOOL_ROUNDS` (1 of 8 used) or history (4 messages). Follow-ups:
    - [x] A plank came out as `sets: 2, reps: 1` + "2 × 30 s" in the notes: gym steps now have `hold_s` (seconds per set instead of reps; estimate, cue "3×30 s", `.fit` timed sets, editor "Hold", prompt) — *fixed 11/26*.
    - [ ] The replan left the next week's outline label "semaine allégée" (a deload) right after the return from a break (`outline: []`): the replan prompt could ask to revisit the outline weeks it affects.
    - [ ] It swapped the 12/03 pursuit-pace 3 × 2 km for 2 × standing 500 m (the missed 11/24 content), dropping the week's only longer track effort — watch whether replans keep each session's purpose.
  - [x] Streaming replies (SSE) instead of one request per turn — *done 11/18*, checked live through the Vite proxy (thinking at 1.6 s, tool status, text from 4.3 s, usage recorded); a turn survives closing the page. Not yet checked through prod Caddy (`encode zstd gzip` should flush SSE).
  - Follow-ups: a daily readiness check-in and post-session debriefs were proposed but not chosen for v1.

- [ ] 🟡 Sprint W checks on real devices and accounts — *added 11/11; all but W8 done 11/18*
  - ~~W2: the user's review of the 16 presets~~ — done 11/18 (blue line / ligne bleue, pursuit lap repeats 2 × 4, threshold renamed 2 × 15, 30/30 on at 125–135 %, French wording).
  - ~~W5: `.fit` on a real Garmin/Wahoo, `.zwo` in Zwift, `.erg`/`.mrc` in an ERG app~~ — done 11/18 (all load; Zwift on Windows reads `%LOCALAPPDATA%\Zwift\Workouts\<id>`, no longer Documents; track steps come out as timed free rides, as designed).
  - ~~W6: push against a real Intervals.icu account~~ — done 11/18 (user: one event per plan, edits/skip/delete follow, cue text and "press lap" on the Garmin all fine).
  - ~~W7: the stem strip printed at 5 × 15 cm; the lock-screen card under the phone clock~~ — done 11/18 (cards now download as files instead of opening the share sheet, `bc88fe6`; print size and lock screen fine).
  - W8: step placement on a real ERG trainer ride and a real road ride (pauses inside a block, loosely followed recoveries).
  - ~~W3/W4: library, editor and plan dialog on a real phone~~ — done 11/18 (no issues).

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

- [ ] 🟡 Running and trail running — *added 11/17*
  - Why: athletes cross-train; the activity-type groundwork (0026) is in place.
  - Notes: add `running`/`trail_running` to `activities/kinds.py` (+ `classify` for Run/TrailRun), the `--color-type-*` tokens, icons and i18n; let Intervals.icu/Strava `is_wanted` accept runs. Power analysis already reads only `CYCLING_TYPES`. Open questions: pace instead of speed in stats/streams, running TSS (rTSS/HR-based), no session linking.

- [ ] 🟢 Same-named tracks on the records board — *added 10/19*
  - Why: sqorz re-creates a track under new ids (the LS-03407 export has two "Tour complet"), so pickers and the board can list the same place twice, and records don't carry over between the copies.
  - Notes: needs a way to merge tracks (track settings is the natural home); distinct ids are kept apart on purpose until then.

## 🗺️ Deferred to v2+

- **Plan templates** — save a training plan's phases/weekly structure and re-apply it shifted to a new goal date (useful for coaches with several athletes). Proposed with training plans (2026-11-18), not built.

- [ ] 🟢 Training-plan recommendations — *added 7/23*
  - Notes: additive module over existing fact tables.

- [ ] 🟢 Celery/Redis for background jobs — *added 7/23*
  - Notes: only if APScheduler's simplicity stops being enough.

- [ ] 🟢 TimescaleDB — *added 7/23*
  - Notes: only if plain-Postgres progression queries get slow.

## ✅ Done

- [x] UI reorganization: five hubs (Home, Log, Train, Progress, Gear + Club/Coaching) instead of 16 top-level items, sub-tabs on phones and in the collapsed sidebar, Progress → Fitness (lap progression moved to Records), Home as "Today" (next plans, form, latest activity) with a sport-gated Track section, "My sports" (`Athlete.sports`, migration 0030) gating Power/Aero/Records/Equipment/Tools, three breakpoints, language/theme out of the More sheet — *added 11/19, done 11/19*. Next for running: a `running` entry in `kinds.ATHLETE_SPORTS` + `features/sports/registry.ts` with its pages (pace instead of power).
- **Training plans (2026-11-18)** — `TrainingPlan` per sport with its own goal/date/hours, phases (timeline + suggested periodization), week outline, progress (planned vs done per week); created by the athlete, a coach or the AI coach (intake can target a plan); several at once; delete removes only sessions still to ride. Goal fields left the AI coach "About me" tab; migration 0027 turns the old AI program into a plan. Browser-checked on an isolated stack; the AI flow only with the scripted model.
- [x] Activity types: cycling / track / indoor / strength / other, guessed from the source (FIT sub-sport, Intervals.icu/Strava type; track while linked to a sqorz session), set by the athlete with the name from the recording header; type colours in the Log list/calendar with a type filter, weekly time/load by type on Progress, power curve/CP/FTP read rides only, gym never auto-links (migration 0026; `python -m app.activities.cli reclassify` refines older FIT uploads) — *added 11/17, done 11/17*
- [x] Sprint AI — AI coach on Mistral: admin-approved access + consent + monthly token cap, intake interview → program proposal, chat that reads and proposes plan changes (athlete accepts every change; coach plans locked, coach may edit AI plans), weekly reports at the athlete's chosen time, missed-session replan, coach-view tab (migration 0025) — *added 11/12, done 11/12*
- [x] Sprint W — Workout builder & library: W1 model/CRUD (0020), W2 presets, W3 library + editor, W4 scheduling (0021; plan dialog requires a library workout, shown read-only, since 11/11), W5 .fit/.zwo/.erg/.mrc, W6 Intervals.icu push (0022; pushed at once since 11/11, deletes by event id), W7 workout card PNG, W8 power-step compliance (0023) — *added 10/30, done 11/11*
- [x] Sync log showed a handed-on transponder's polls to its previous athlete (migration 0024) — *added 11/11, fixed 11/11*
- [x] Coaching rework: per-athlete summary + read-only coach view (`/coach/athletes/:id`), coaches limited to comments and plans (`require_athlete_editor`), no more "view as" for coaches — *added 10/30, done 10/30*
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
- [x] Phase 9 — Equipment, goals, engagement: T9.1 bikes & gears, T9.1b saved bikes everywhere, T9.2 goals, T9.3 planned sessions, T9.4 opt-in club leaderboard — *done 10/20*
- [x] Phase 8 — Aero lab: T8.1 CdA/Crr estimation, T8.2 aero tests, T8.3 `/aero` UI — *done 10/20*
- [x] Phase 7 — External activities: T7.1 data model, T7.2 FIT/TCX/GPX upload, T7.3 metrics engine, T7.4 sqorz fusion, T7.5 Intervals.icu, T7.6 Strava, T7.7 import hub/log/activity pages — *done 10/20*
- [x] Phase 6 — Performance tools: T6.1 physics core, T6.2 `/tools` + trackside board — *done 10/20*
- [x] Phase 5 — Production on OVH VPS: T5.1 prod compose, T5.2 backups, T5.3 server/deploy scripts, T5.4 logs/health/admin, T5.5 first deploy + e2e — *done 10/20*
- [x] Phase 4 — Clubs & coaching (M4b): T4.1 clubs, T4.2 coach links, T4.3 comments, T4.4 club pages/switcher/dashboard — *done 10/19*
- [x] Phase 3 — Track analytics: T3.1 efforts, T3.2 multi-lap distances, T3.3 records, T3.4 session editing, T3.5 track settings, T3.6 session detail, T3.7 records/progress pages — *done 10/19*
- [x] Phase 2 — Athlete profile & account: T2.1 profile/metrics, T2.2 password/export/delete, T2.3 settings pages — *done 10/19*
- [x] Phase 1 — Design system & app shell: T1.1 tokens/themes, T1.2 components, T1.3 i18n, T1.4 AppShell, T1.5 PWA, T1.6 restyle, T1.7 velodrome diagram — *done 10/19*
- [x] Phase 0 — Foundation: T0.1 sqorz refactor step 1, T0.2 `/api` prefix, T0.3 Vitest + CI, T0.4 `.env` dev compose — *done 10/19*
- [x] M4b — Roster management + coach dashboard — *added 7/23, resolved 10/19 (Phase 4)*
- [x] Fuller `.env`-based config for dev compose — *added 7/23, resolved 10/19 (T0.4)*
- [x] Multi-lap custom-distance metric — *added 7/24, resolved 10/19 (T3.2)*
- [x] Click action for track-diagram checkpoint flags — *added 7/24, resolved 10/19 (T3.6)*
- [x] Validate the sqorz response schema — *added 7/23, resolved 7/29*
- [x] Dev Postgres volume orphaned by the Track Trainer → ApexCycling rename — *added 7/27, resolved 7/29*
- [x] "Keep me logged in" login option — *added 7/23, resolved 7/29*
- [x] Prod Let's Encrypt issuance verified against a real domain — *added 7/27, resolved 10/20 (T5.5)*
- [x] Rename project from Track Trainer to ApexCycling — *done 7/27*
- [x] Post-M3 schema change — per-athlete private training data copies — *done 7/24*
- [x] Track sensor schema + SVG track diagram + dashboard sidebar shell — *done 7/24*
- [x] M1–M5 — Auth/tenancy, sqorz ingestion + worker, normalization, SPA charts, prod images/Caddy/CI — *done 7/23*
---

## Item template (copy when adding new)

- [ ] 🟡 Title — *added MM/DD*
  - Details / repro / notes
