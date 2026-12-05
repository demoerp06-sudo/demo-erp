import logging
from core.http import Router, HttpError, uid, day_of_week
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit
from utils.hod_scope import resolve_hod_department_id
from services.notify import create_notification
from services.push import send_push_to_user

router = Router()
log = logging.getLogger(__name__)
PERIOD_SQL = """SELECT tt.*, s.name as subject_name, s.code as subject_code, c.name as class_name, sec.name as section_name,
       b.name as batch_name, r.room_number, r.floor {extra}
    FROM timetable_entries tt JOIN subjects s ON tt.subject_id = s.id JOIN classes c ON tt.class_id = c.id
    JOIN sections sec ON tt.section_id = sec.id JOIN batches b ON tt.batch_id = b.id JOIN rooms r ON tt.room_id = r.id
    {joins} WHERE tt.teacher_id = $1 AND tt.day_of_week = $2 ORDER BY tt.period_number ASC"""


def _db_today():
    return query_one("SELECT TO_CHAR(CURRENT_DATE, 'YYYY-MM-DD') as today")['today']


@router.post('/absence', authenticate, require_roles('HOD', 'PRINCIPAL', 'ADMIN', 'TEACHER'))
def absence(req):
    b = req.body
    tid, date = b.get('teacher_id'), b.get('date')
    if not tid or not date:
        raise HttpError(400, 'teacher_id and date are required.')
    if req.user['role'] == 'TEACHER':
        own = query_one('SELECT id FROM teacher_profiles WHERE user_id = $1', [req.user['id']])
        if not own or own['id'] != tid:
            raise HttpError(403, 'You can only mark yourself absent.')
    dow = day_of_week(date)
    aid = uid('abs-')
    execute("""INSERT INTO teacher_absences (id, teacher_id, date, reason, status) VALUES ($1,$2,$3,$4,'RECORDED')
               ON CONFLICT (teacher_id, date) DO UPDATE SET reason = EXCLUDED.reason, status = 'RECORDED'""",
            [aid, tid, date, b.get('reason') or 'Absent/Leave'])
    affected = query(PERIOD_SQL.format(extra=', u.name as teacher_name',
                                       joins='JOIN teacher_profiles tp ON tt.teacher_id = tp.id JOIN users u ON tp.user_id = u.id'), [tid, dow])
    log_audit(req, 'TEACHER_MARKED_ABSENT', 'teacher_absences', aid, {
        'teacher_id': tid, 'date': date, 'affected_count': len(affected),
        'periods': [{'period': p['period_number'], 'subject': p['subject_name'], 'class': p['class_name'], 'room': p['room_number']} for p in affected]})
    return {'success': True, 'message': f'Teacher marked absent. {len(affected)} timetable period(s) require substitution.',
            'absenceId': aid, 'affectedPeriods': affected}


@router.get('/center', authenticate, require_roles('HOD', 'PRINCIPAL', 'ADMIN'))
def center(req):
    branch = req.query.get('branch_id') or req.user['branch_id']
    date = req.query.get('date') or _db_today()
    dow = day_of_week(date)
    hod = resolve_hod_department_id(req)
    sp, ssql = [branch], """SELECT tp.id as teacher_id, u.name as teacher_name, tp.employee_id, d.name as department_name, d.id as department_id
        FROM teacher_profiles tp JOIN users u ON tp.user_id = u.id LEFT JOIN departments d ON tp.department_id = d.id
        WHERE u.branch_id = $1 AND u.is_active = 1"""
    if hod:
        sp.append(hod); ssql += f' AND tp.department_id = ${len(sp)}'
    scoped = query(ssql + ' ORDER BY u.name ASC', sp)
    ap, asql = [date, branch], """SELECT ta.*, u.name as teacher_name, u.phone as teacher_phone, tp.employee_id, d.name as department_name, d.id as department_id
        FROM teacher_absences ta JOIN teacher_profiles tp ON ta.teacher_id = tp.id JOIN users u ON tp.user_id = u.id
        LEFT JOIN departments d ON tp.department_id = d.id WHERE ta.date = $1 AND ta.status = 'RECORDED' AND u.branch_id = $2"""
    if hod:
        ap.append(hod); asql += f' AND tp.department_id = ${len(ap)}'
    absences = query(asql, ap)
    absent_ids = [a['teacher_id'] for a in absences]
    present = [t for t in scoped if t['teacher_id'] not in absent_ids]
    reqs = []
    for ab in absences:
        for entry in query(PERIOD_SQL.format(extra='', joins=''), [ab['teacher_id'], dow]):
            ex = query_one("""SELECT sa.*, sub_u.name as substitute_teacher_name, sub_tp.employee_id as substitute_employee_id
                FROM substitution_assignments sa JOIN teacher_profiles sub_tp ON sa.substitute_teacher_id = sub_tp.id
                JOIN users sub_u ON sub_tp.user_id = sub_u.id WHERE sa.timetable_entry_id = $1 AND sa.date = $2""", [entry['id'], date])
            rec = None
            if not ex:
                busy = [r['teacher_id'] for r in query('SELECT DISTINCT teacher_id FROM timetable_entries WHERE branch_id = $1 AND day_of_week = $2 AND period_number = $3',
                                                       [branch, dow, entry['period_number']])]
                busy_subs = [r['substitute_teacher_id'] for r in query("""SELECT sa.substitute_teacher_id FROM substitution_assignments sa
                    JOIN timetable_entries tt ON sa.timetable_entry_id = tt.id WHERE tt.branch_id = $1 AND sa.date = $2 AND tt.period_number = $3""",
                                                                       [branch, date, entry['period_number']])]
                exclude = list(dict.fromkeys([*busy, *busy_subs, *absent_ids]))
                rec = query_one("""SELECT tp.id as teacher_id, u.name as teacher_name, tp.employee_id, d.name as department_name
                    FROM teacher_profiles tp JOIN users u ON tp.user_id = u.id LEFT JOIN departments d ON tp.department_id = d.id
                    WHERE u.branch_id = $1 AND u.is_active = 1 AND NOT (tp.id = ANY($2::text[]))
                    ORDER BY (tp.department_id = $3) DESC, u.name ASC LIMIT 1""",
                                [branch, exclude or ['__none__'], ab['department_id']])
            reqs.append({'absence': ab, 'timetableEntry': entry, 'dayOfWeek': dow, 'date': date, 'substitutionAssignment': ex or None,
                         'recommendedSubstitute': rec or None, 'status': ex['status'] if ex else 'SUBSTITUTION REQUIRED'})
    return {'date': date, 'dayOfWeek': dow, 'absentTeacherCount': len(absences), 'absences': absences, 'absentTeacherIds': absent_ids,
            'presentTeachers': present, 'scopedToDepartment': hod, 'requirements': reqs}


@router.get('/available-teachers', authenticate, require_roles('HOD', 'PRINCIPAL', 'ADMIN', 'TEACHER'))
def available(req):
    q = req.query
    branch = q.get('branch_id') or req.user['branch_id']
    date = q.get('date') or _db_today()
    dow = q.get('day_of_week') or 'Monday'
    try:
        period = int(float(q.get('period_number'))) or 1
    except (TypeError, ValueError):
        period = 1
    dept = resolve_hod_department_id(req) or q.get('department_id') or None
    params = [branch]
    sql = """SELECT tp.id as teacher_id, tp.employee_id, u.name, u.phone, u.avatar_url, d.id as department_id, d.name as department_name,
           d.code as department_code, tp.designation, tp.qualification
        FROM teacher_profiles tp JOIN users u ON tp.user_id = u.id LEFT JOIN departments d ON tp.department_id = d.id
        WHERE u.branch_id = $1 AND u.is_active = 1"""
    if dept:
        params.append(dept); sql += f' AND tp.department_id = ${len(params)}'
    if q.get('exclude_teacher_id'):
        params.append(q['exclude_teacher_id']); sql += f' AND tp.id != ${len(params)}'
    teachers = query(sql + ' ORDER BY u.name ASC', params)
    busy = {r['teacher_id'] for r in query('SELECT DISTINCT teacher_id FROM timetable_entries WHERE branch_id = $1 AND day_of_week = $2 AND period_number = $3', [branch, dow, period])}
    subs = {r['substitute_teacher_id'] for r in query("""SELECT sa.substitute_teacher_id FROM substitution_assignments sa
        JOIN timetable_entries tt ON sa.timetable_entry_id = tt.id WHERE tt.branch_id = $1 AND sa.date = $2 AND tt.period_number = $3""", [branch, date, period])}
    absent = {r['teacher_id'] for r in query("SELECT teacher_id FROM teacher_absences WHERE date = $1 AND status = 'RECORDED'", [date])}
    out = []
    for t in teachers:
        ab, cl, sd = t['teacher_id'] in absent, t['teacher_id'] in busy, t['teacher_id'] in subs
        out.append({**t, 'isFree': not ab and not cl and not sd, 'isAbsent': ab, 'hasTimetableClass': cl, 'hasSubDuty': sd,
                    'statusLabel': 'ABSENT' if ab else 'IN CLASS' if cl else 'ON SUB DUTY' if sd else 'FREE PERIOD'})
    out.sort(key=lambda x: not x['isFree'])  # stable: free first
    return {'periodNumber': period, 'dayOfWeek': dow, 'date': date, 'teachers': out}


@router.post('/assign', authenticate, require_roles('HOD', 'PRINCIPAL', 'ADMIN', 'TEACHER'))
def assign(req):
    b = req.body
    eid, date, orig, sub = b.get('timetable_entry_id'), b.get('date'), b.get('original_teacher_id'), b.get('substitute_teacher_id')
    if not (eid and date and orig and sub):
        raise HttpError(400, 'Missing required parameters for substitution assignment.')
    if req.user['role'] == 'TEACHER':
        own = query_one('SELECT id FROM teacher_profiles WHERE user_id = $1', [req.user['id']])
        if not own or own['id'] != orig:
            raise HttpError(403, 'You can only assign a substitute for your own periods.')
    sid = uid('sub-')
    execute("""INSERT INTO substitution_assignments (id, timetable_entry_id, date, original_teacher_id, substitute_teacher_id, assigned_by, status, remarks)
        VALUES ($1,$2,$3,$4,$5,$6,'ASSIGNED',$7) ON CONFLICT (id) DO UPDATE SET substitute_teacher_id = EXCLUDED.substitute_teacher_id, remarks = EXCLUDED.remarks""",
            [sid, eid, date, orig, sub, req.user['id'], b.get('remarks') or 'Assigned by HOD'])
    tt = query_one('SELECT * FROM timetable_entries WHERE id = $1', [eid])
    if tt:
        lec = query_one('SELECT id FROM lecture_sessions WHERE timetable_entry_id = $1 AND date = $2', [eid, date])
        if lec:
            execute("UPDATE lecture_sessions SET substitute_teacher_id = $1, teacher_status = 'SUBSTITUTE' WHERE id = $2", [sub, lec['id']])
        else:
            room = query_one('SELECT floor FROM rooms WHERE id = $1', [tt['room_id']])
            execute("""INSERT INTO lecture_sessions (id, branch_id, timetable_entry_id, date, academic_year, class_id, section_id, batch_id, subject_id,
                teacher_id, substitute_teacher_id, room_id, floor, scheduled_start, scheduled_end, teacher_status, finalization_status)
                VALUES ($1,$2,$3,$4,'2026-27',$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,'SUBSTITUTE','PENDING')""",
                    [uid('lec-'), tt['branch_id'], eid, date, tt['class_id'], tt['section_id'], tt['batch_id'], tt['subject_id'], orig, sub,
                     tt['room_id'], room['floor'] if room else 1, tt['start_time'], tt['end_time']])
    log_audit(req, 'SUBSTITUTION_ASSIGNED', 'substitution_assignments', sid, {'timetable_entry_id': eid, 'date': date,
              'original_teacher_id': orig, 'substitute_teacher_id': sub, 'assigned_by': req.user['id']})
    try:
        su = query_one('SELECT tp.user_id FROM teacher_profiles tp WHERE tp.id = $1', [sub])
        if su and su['user_id'] and tt:
            subj = query_one('SELECT name FROM subjects WHERE id = $1', [tt['subject_id']])
            cls = query_one('SELECT name FROM classes WHERE id = $1', [tt['class_id']])
            sec = query_one('SELECT name FROM sections WHERE id = $1', [tt['section_id']])
            msg = (f"You've been assigned as a substitute on {date}, period {tt['period_number']} ({tt['start_time']}-{tt['end_time']}): "
                   f"{(subj or {}).get('name') or 'a class'} — {(cls or {}).get('name') or ''}{(sec or {}).get('name') or ''}.")
            create_notification(su['user_id'], 'Substitution Duty Assigned', msg, 'my-schedule')
            send_push_to_user(su['user_id'], {'title': 'Substitution Duty Assigned', 'body': msg, 'data': {'type': 'substitution', 'id': sid}})
    except Exception as e:
        log.error('Failed to notify substitute teacher: %s', e)
    return {'success': True, 'message': 'Substitute teacher assigned successfully and the substitute has been notified.', 'substitutionId': sid}
