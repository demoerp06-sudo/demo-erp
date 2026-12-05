import datetime as dt
import json
import logging
from core.http import Router, HttpError, uid
from core.db import query, query_one, execute, transaction
from core.auth import authenticate, require_roles
from core.audit import log_audit
from services import sms, face

router = Router()
log = logging.getLogger(__name__)
MARKERS = ('FLOOR_ATTENDER', 'TEACHER', 'HOD', 'ADMIN')


def _r1(x):
    return int(x) if float(x).is_integer() else x


@router.get('/lecture/:lectureSessionId', authenticate)
def lecture(req):
    lid = req.params['lectureSessionId']
    lec = query_one("""SELECT ls.*, c.name as class_name, sec.name as section_name, b.name as batch_name, s.name as subject_name
        FROM lecture_sessions ls JOIN classes c ON ls.class_id = c.id JOIN sections sec ON ls.section_id = sec.id
        JOIN batches b ON ls.batch_id = b.id JOIN subjects s ON ls.subject_id = s.id WHERE ls.id = ?""", [lid])
    if not lec:
        raise HttpError(404, 'Lecture session not found.')
    students = query("""SELECT sp.*, u.username, ar.id as attendance_record_id, ar.status as current_status,
           ar.detection_confidence, ar.match_status, ar.updated_at as attendance_updated_at
        FROM student_profiles sp LEFT JOIN users u ON sp.user_id = u.id
        LEFT JOIN attendance_records ar ON ar.student_id = sp.id AND ar.lecture_session_id = ?
        WHERE sp.class_id = ? AND sp.section_id = ? AND sp.batch_id = ? ORDER BY sp.name ASC""",
                     [lid, lec['class_id'], lec['section_id'], lec['batch_id']])
    out = []
    for s in students:
        conf = s['detection_confidence']
        out.append({**s, 'status': s['current_status'] or 'PRESENT', 'match_status': s['match_status'] or 'MANUAL',
                    'detection_confidence': float(conf) if conf is not None else 1.0})
    return {'lecture': lec, 'isFinalized': lec['finalization_status'] == 'COMPLETED', 'students': out}


@router.post('/save-draft', authenticate, require_roles(*MARKERS))
def save_draft(req):
    b = req.body
    lid, records = b.get('lecture_session_id'), b.get('records')
    if not lid or not isinstance(records, list):
        raise HttpError(400, 'lecture_session_id and records array are required.')
    lec = query_one('SELECT finalization_status FROM lecture_sessions WHERE id = ?', [lid])
    if not lec:
        raise HttpError(404, 'Lecture session not found.')
    if lec['finalization_status'] == 'COMPLETED' and req.user['role'] not in ('ADMIN', 'PRINCIPAL'):
        raise HttpError(400, 'Attendance has already been finalized and locked.')
    with transaction() as tx:
        for r in records:
            tx.execute("""INSERT INTO attendance_records (id, lecture_session_id, student_id, status, detection_confidence, match_status, marked_by, updated_at)
                VALUES ($1,$2,$3,$4,$5,$6,$7,CURRENT_TIMESTAMP) ON CONFLICT(lecture_session_id, student_id) DO UPDATE SET
                status = EXCLUDED.status, detection_confidence = EXCLUDED.detection_confidence, match_status = EXCLUDED.match_status,
                marked_by = EXCLUDED.marked_by, updated_at = CURRENT_TIMESTAMP""",
                       [uid('att-'), lid, r.get('student_id'), r.get('status'), r.get('confidence') or None,
                        r.get('match_status') or 'MANUAL', req.user['id']])
    log_audit(req, 'ATTENDANCE_DRAFT_SAVED', 'attendance_records', lid,
              {'count': len(records), 'presentCount': sum(1 for r in records if r.get('status') == 'PRESENT')})
    return {'success': True, 'message': 'Attendance draft saved successfully.'}


@router.post('/photo-suggestions', authenticate, require_roles(*MARKERS))
def photo_suggestions(req):
    b = req.body
    lid, photo = b.get('lecture_session_id'), b.get('photo_url')
    if not lid:
        raise HttpError(400, 'lecture_session_id is required.')
    try:
        analysis = face.process_classroom_photo(lid, photo or '')
        execute('INSERT INTO attendance_photos (id, lecture_session_id, photo_url, detections_json) VALUES (?,?,?,?)',
                [uid('att-photo-'), lid, photo or '/uploads/classroom_photos/default.jpg', json.dumps(analysis)])
        if photo:
            execute('UPDATE lecture_sessions SET classroom_photo_url = ? WHERE id = ?', [photo, lid])
        return {'success': True, 'message': 'Photo processed through local face detection model. Human verification required before finalization.',
                'analysis': analysis}
    except Exception as e:
        log.exception('Face detection processing failed')
        raise HttpError(500, 'Local CV model processing failed: ' + str(e))


@router.post('/finalize', authenticate, require_roles(*MARKERS))
def finalize(req):
    b = req.body
    lid, records = b.get('lecture_session_id'), b.get('records')
    if not lid:
        raise HttpError(400, 'lecture_session_id is required.')
    if isinstance(records, list) and records:
        with transaction() as tx:
            for r in records:
                tx.execute("""INSERT INTO attendance_records (id, lecture_session_id, student_id, status, detection_confidence, match_status, marked_by, verified_by, updated_at)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,CURRENT_TIMESTAMP) ON CONFLICT(lecture_session_id, student_id) DO UPDATE SET
                    status = EXCLUDED.status, detection_confidence = EXCLUDED.detection_confidence, match_status = EXCLUDED.match_status,
                    verified_by = EXCLUDED.verified_by, updated_at = CURRENT_TIMESTAMP""",
                           [uid('att-'), lid, r.get('student_id'), r.get('status'), r.get('confidence') or None,
                            r.get('match_status') or 'MANUAL', req.user['id'], req.user['id']])
    execute("UPDATE lecture_sessions SET finalization_status = 'COMPLETED', remarks = COALESCE(?, remarks) WHERE id = ?",
            [b.get('remarks') or None, lid])
    absent = [r.get('student_id') for r in records if r.get('status') == 'ABSENT'] if isinstance(records, list) else []
    if absent:
        today = dt.date.today()
        for s in query('SELECT id, name, branch_id, parent_phone, parent_name FROM student_profiles WHERE id = ANY(?)', [absent]):
            if not s['parent_phone']:
                continue
            sms.send_async(s['branch_id'], s['parent_phone'],
                           f"SIR MV PU College: {s['name']} was marked ABSENT for a lecture today ({today.day}/{today.month}/{today.year}). Please contact the class teacher if this is unexpected.",
                           'ATTENDANCE_ABSENT', recipient_name=f"{s['parent_name'] or 'Parent'} ({s['name']})",
                           related_entity_type='student', related_entity_id=s['id'], sent_by=req.user['id'])
    counts = query_one("""SELECT COUNT(*) as total,
          COALESCE(SUM(CASE WHEN status = 'PRESENT' THEN 1 ELSE 0 END), 0) as present,
          COALESCE(SUM(CASE WHEN status = 'ABSENT' THEN 1 ELSE 0 END), 0) as absent,
          COALESCE(SUM(CASE WHEN status = 'LATE' THEN 1 ELSE 0 END), 0) as late
        FROM attendance_records WHERE lecture_session_id = ?""", [lid])
    log_audit(req, 'ATTENDANCE_FINALIZED', 'lecture_sessions', lid,
              {**{k: counts[k] for k in ('total', 'present', 'absent', 'late')}, 'finalized_by': req.user['name']})
    return {'success': True, 'message': 'Attendance successfully finalized and locked.', 'counts': counts}


def _resolve_student(req):
    requested = req.params['studentId']
    sid = req.user.get('student_id') if req.user['role'] == 'STUDENT' else requested
    if req.user['role'] == 'STUDENT' and req.user.get('student_id') != requested:
        raise HttpError(403, 'Access denied: you can only view your own attendance.')
    return sid


@router.get('/student/:studentId/calendar', authenticate)
def student_calendar(req):
    sid = _resolve_student(req)
    if not sid:
        raise HttpError(400, 'student_id could not be resolved.')
    month = req.query.get('month') or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m')
    rows = query("""SELECT ls.date, COUNT(*) as total,
           COALESCE(SUM(CASE WHEN ar.status = 'PRESENT' THEN 1 ELSE 0 END), 0) as present,
           COALESCE(SUM(CASE WHEN ar.status = 'ABSENT' THEN 1 ELSE 0 END), 0) as absent,
           COALESCE(SUM(CASE WHEN ar.status = 'LATE' THEN 1 ELSE 0 END), 0) as late,
           COALESCE(SUM(CASE WHEN ar.status IN ('EXCUSED', 'MEDICAL', 'ON_LEAVE') THEN 1 ELSE 0 END), 0) as excused
        FROM attendance_records ar JOIN lecture_sessions ls ON ar.lecture_session_id = ls.id
        WHERE ar.student_id = ? AND ls.date LIKE ? GROUP BY ls.date ORDER BY ls.date ASC""", [sid, f'{month}%'])
    overall = query_one("""SELECT COUNT(*) as total, COALESCE(SUM(CASE WHEN ar.status IN ('PRESENT', 'LATE') THEN 1 ELSE 0 END), 0) as attended
        FROM attendance_records ar WHERE ar.student_id = ?""", [sid])
    ot, oa = int(overall['total']), int(overall['attended'])
    days = []
    for r in rows:
        total, pr, ab, la, ex = int(r['total']), int(r['present']), int(r['absent']), int(r['late']), int(r['excused'])
        att = pr + la
        days.append({'date': r['date'], 'total': total, 'present': pr, 'absent': ab, 'late': la, 'excused': ex,
                     'percentage': _r1(round(att / total * 1000) / 10) if total > 0 else 0,
                     'status': 'ABSENT' if ab == total else 'PRESENT' if att == total else 'PARTIAL'})
    return {'month': month, 'days': days, 'overallPercentage': _r1(round(oa / ot * 1000) / 10) if ot > 0 else 0,
            'overallTotal': ot, 'overallAttended': oa}


@router.get('/student/:studentId/day', authenticate)
def student_day(req):
    sid = _resolve_student(req)
    date = req.query.get('date')
    if not date:
        raise HttpError(400, 'date is required (YYYY-MM-DD).')
    periods = query("""SELECT ls.id as lecture_session_id, ls.scheduled_start, ls.scheduled_end, te.period_number,
           s.name as subject_name, u.name as teacher_name, r.room_number,
           COALESCE(ar.status, 'NOT_MARKED') as status, NULL::text as attendance_remarks
        FROM lecture_sessions ls JOIN subjects s ON ls.subject_id = s.id JOIN teacher_profiles tp ON ls.teacher_id = tp.id
        JOIN users u ON tp.user_id = u.id JOIN rooms r ON ls.room_id = r.id
        LEFT JOIN timetable_entries te ON ls.timetable_entry_id = te.id
        LEFT JOIN attendance_records ar ON ar.lecture_session_id = ls.id AND ar.student_id = ?
        WHERE ls.date = ? AND ls.class_id = (SELECT class_id FROM student_profiles WHERE id = ?)
          AND ls.section_id = (SELECT section_id FROM student_profiles WHERE id = ?)
          AND ls.batch_id = (SELECT batch_id FROM student_profiles WHERE id = ?)
        ORDER BY COALESCE(te.period_number, 0) ASC, ls.scheduled_start ASC""", [sid, date, sid, sid, sid])
    return {'date': date, 'periods': periods}
