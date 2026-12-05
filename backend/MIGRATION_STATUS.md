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
| teachers, reports, hostel, outpass, substitutions, parent-connect, floor-attender, board-marks, question-papers, paper-studio | TODO |
| timetable-generator (+engine), exam-management (+allocation engine, OMR, question-paper engine), OTP service | TODO |

Differences / notes
- `GET /api/attendance/student/:id/day` referenced a non-existent column `ar.remarks` in the Express code (always a 500); it now returns `NULL` for `attendance_remarks`.
- `/api/batches` and `/api/classes` use grouped queries instead of one query per row (same JSON, far fewer round trips).
- `routes/sms.ts` was never mounted in `index.ts`, so it is not ported.
- int8/numeric columns are returned as strings and dates as ISO strings, exactly like `node-pg`.
