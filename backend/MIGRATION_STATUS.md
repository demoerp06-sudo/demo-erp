# Express → Django backend migration

Same API (`/api/...`), same JWT (HS256, same `JWT_SECRET`, same claims — existing tokens and the
frontend's `sirmv_token` keep working), same Postgres schema and the same SQL. No frontend change.

Run: `cd backend && pip install -r requirements.txt && DATABASE_URL=... gunicorn config.wsgi:application`
Dev: `python manage.py runserver 5000`

How a route ports (1:1): `router.get('/:id', authenticate, require_roles('ADMIN'))` + `def handler(req)`; return a dict
(200) or `(dict, status)`; `raise HttpError(404, 'msg')` → `{"error": "msg"}`. See `apps/batches.py`.

| Module | Status |
|---|---|
| auth, branches, batches, classes, students, staff, tests, lectures, attendance, evening-study | ported + smoke-tested |
| announcements, notifications (+web push), calendar, counselling, discipline, floor-issues, grievances, branding, audit | ported + smoke-tested |
| teachers, hostel, outpass (+OTP), substitutions, floor-attender, board-marks, parent-connect | ported, GET routes smoke-tested |
| reports, paper-studio, question-papers (+engine, OMR, question pools) | ported, smoke-tested (question banks need the `DB_*_URL` env vars) |
| timetable-generator (+engine), exam-management (+allocation engine, batch colours) | ported, tested end to end (rooms, seats, attendance, invigilators, generate, publish) |

All 35 mounted Express route modules are now ported. `routes/sms.ts` was never mounted in `index.ts`, so it is not ported.

Tests (scratch DB only, they create and delete their own rows): `tests/smoke_all.py` (every GET route as ADMIN),
`tests/smoke_writes.py`, `tests/smoke_exam_flow.py`. Run with `DATABASE_URL=... python tests/<file>.py`.

Differences / notes
- `GET /api/attendance/student/:id/day` referenced a non-existent column `ar.remarks` in the Express code (always a 500); it now returns `NULL` for `attendance_remarks`.
- `/api/batches` and `/api/classes` use grouped queries instead of one query per row (same JSON, far fewer round trips).
- `routes/sms.ts` was never mounted in `index.ts`, so it is not ported.
- int8/numeric columns are returned as strings and dates as ISO strings, exactly like `node-pg`.
- Fixed pre-existing Express bugs found while porting (behaviour is now what the code evidently intended):
  - `PUT /exam-management/sessions/:id/seats/swap` hit `UNIQUE(session, room, seat)` when both students sat in the same room; both rows are now parked on temporary seat numbers first.
  - `ensureRequiredDepartments` (teachers) failed with "inconsistent types deduced for parameter $2"; the parameters are now cast to `varchar`.
  - Exam-management weekday lookup and the invigilator QR time window built a `Date` from a `Date` object (invalid, so teaching-conflict checks never matched and the QR window never rejected). Now a real weekday, and the QR window (30 min before start to end) is evaluated in `COLLEGE_TZ` (default `Asia/Kolkata`).
  - Exam notification text printed JS `Date.toString()` for the exam date; it now prints `YYYY-MM-DD`.
- Paper Studio keeps its `{detail: ...}` error shape and the 5-minute GET memo cache (per worker process, like the single Node process).
- Not ported on purpose: the optional `postgres-seed.ts` / `schema.sql` tooling. Keep using the existing schema and seed scripts against the same database.
