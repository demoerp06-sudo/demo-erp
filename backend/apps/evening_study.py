import datetime as dt
from core.http import Router, HttpError, uid
from core.db import query, query_one, execute, transaction
from core.auth import authenticate, require_roles
from core.audit import log_audit

router = Router()
SESSION_SQL = """SELECT ess.*, u.name as supervisor_name FROM evening_study_sessions ess
                 LEFT JOIN users u ON ess.supervisor_id = u.id WHERE """


@router.get('/session', authenticate)
def session(req):
    q = req.query
    branch = q.get('branch_id') or req.user['branch_id']
    date = q.get('date') or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d')
    hall = q.get('study_hall') or 'Study Hall 1 (Dr. Sir MV Block)'
    s = query_one(SESSION_SQL + 'ess.branch_id = ? AND ess.date = ? AND ess.study_hall = ?', [branch, date, hall])
    if not s:
        id_ = uid('ess-')
        execute("""INSERT INTO evening_study_sessions (id, branch_id, date, study_hall, floor, start_time, end_time, supervisor_id, remarks)
                   VALUES (?, ?, ?, ?, 2, '18:30', '21:00', ?, 'Evening study session')""", [id_, branch, date, hall, req.user['id']])
        s = query_one(SESSION_SQL + 'ess.id = ?', [id_])
    students = query("""SELECT sp.*, c.name as class_name, sec.name as section_name, b.name as batch_name,
           esa.id as attendance_id, esa.entry_time, esa.exit_time, esa.duration_minutes,
           COALESCE(esa.status, 'PRESENT') as status, esa.remarks as student_remarks
        FROM student_profiles sp JOIN classes c ON sp.class_id = c.id JOIN sections sec ON sp.section_id = sec.id
        JOIN batches b ON sp.batch_id = b.id
        LEFT JOIN evening_study_attendance esa ON esa.student_id = sp.id AND esa.session_id = ?
        WHERE sp.branch_id = ? ORDER BY sp.name ASC""", [s['id'], branch])
    return {'session': s, 'students': students}


@router.post('/mark', authenticate, require_roles('WARDEN', 'HEAD_WARDEN', 'TEACHER', 'HOD', 'FLOOR_ATTENDER', 'ADMIN', 'PRINCIPAL'))
def mark(req):
    sid, records = req.body.get('session_id'), req.body.get('records')
    if not sid or not isinstance(records, list):
        raise HttpError(400, 'session_id and records array are required.')
    with transaction() as tx:
        for r in records:
            tx.execute("""INSERT INTO evening_study_attendance (id, session_id, student_id, entry_time, exit_time, duration_minutes, status, remarks)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8) ON CONFLICT(session_id, student_id) DO UPDATE SET
                entry_time = EXCLUDED.entry_time, exit_time = EXCLUDED.exit_time, duration_minutes = EXCLUDED.duration_minutes,
                status = EXCLUDED.status, remarks = EXCLUDED.remarks""",
                       [uid('esa-'), sid, r.get('student_id'), r.get('entry_time') or '18:30', r.get('exit_time') or '21:00',
                        r.get('duration_minutes') or 150, r.get('status') or 'PRESENT', r.get('remarks') or ''])
    log_audit(req, 'EVENING_STUDY_ATTENDANCE_MARKED', 'evening_study_sessions', sid, {'totalRecords': len(records)})
    return {'success': True, 'message': 'Evening study attendance saved successfully.'}


@router.get('/reports', authenticate)
def reports(req):
    q = req.query
    sql = """SELECT esa.*, ess.date, ess.study_hall, ess.floor, sp.name as student_name, sp.register_number, sp.is_hostelite,
           c.name as class_name, sec.name as section_name, b.name as batch_name
        FROM evening_study_attendance esa JOIN evening_study_sessions ess ON esa.session_id = ess.id
        JOIN student_profiles sp ON esa.student_id = sp.id JOIN classes c ON sp.class_id = c.id
        JOIN sections sec ON sp.section_id = sec.id JOIN batches b ON sp.batch_id = b.id
        WHERE ess.branch_id = ? AND ess.date BETWEEN ? AND ?"""
    params = [q.get('branch_id') or req.user['branch_id'], q.get('start_date') or '2026-09-01', q.get('end_date') or '2026-09-30']
    if q.get('student_id'):
        sql += ' AND esa.student_id = ?'; params.append(q['student_id'])
    if q.get('study_hall'):
        sql += ' AND ess.study_hall = ?'; params.append(q['study_hall'])
    sql += ' ORDER BY ess.date DESC, sp.name ASC'
    rep = query(sql, params)
    cnt = lambda st: sum(1 for r in rep if r['status'] == st)  # noqa
    return {'summary': {'totalSessions': len({r['session_id'] for r in rep}), 'totalRecords': len(rep),
                        'present': cnt('PRESENT'), 'absent': cnt('ABSENT'), 'late': cnt('LATE'),
                        'leftEarly': cnt('LEFT_EARLY'), 'onLeave': cnt('ON_LEAVE')}, 'report': rep}
