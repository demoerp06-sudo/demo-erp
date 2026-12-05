from core.http import Router, HttpError, uid, today_str, day_of_week
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit
from core.uploads import save_upload

router = Router()


@router.get('/dashboard', authenticate, require_roles('FLOOR_ATTENDER', 'ADMIN', 'PRINCIPAL', 'HOD'))
def dashboard(req):
    q = req.query
    branch = q.get('branch_id') or req.user['branch_id']
    try:
        floor = int(float(q.get('floor'))) or 2
    except (TypeError, ValueError):
        floor = 2
    date = q.get('date') or today_str()
    dow = day_of_week(date)
    rooms = query('SELECT * FROM rooms WHERE branch_id = ? AND floor = ? ORDER BY room_number ASC', [branch, floor])
    ids = [r['id'] for r in rooms]
    scheduled = []
    if ids:
        scheduled = query("""SELECT tt.*, s.name as subject_name, s.code as subject_code, c.name as class_name, sec.name as section_name,
               b.name as batch_name, r.room_number, r.floor, tp.employee_id, u.name as teacher_name, u.phone as teacher_phone
            FROM timetable_entries tt JOIN subjects s ON tt.subject_id = s.id JOIN classes c ON tt.class_id = c.id
            JOIN sections sec ON tt.section_id = sec.id JOIN batches b ON tt.batch_id = b.id JOIN rooms r ON tt.room_id = r.id
            JOIN teacher_profiles tp ON tt.teacher_id = tp.id JOIN users u ON tp.user_id = u.id
            WHERE tt.branch_id = ? AND tt.day_of_week = ? AND tt.room_id = ANY(?)
            ORDER BY tt.period_number ASC, r.room_number ASC""", [branch, dow, ids])
    lectures = []
    for e in scheduled:
        session = query_one("""SELECT ls.*, u_sub.name as substitute_teacher_name, u_fa.name as floor_attender_name, lc.chapter, lc.concept, lc.topic_taught,
               (SELECT COUNT(*) FROM attendance_records WHERE lecture_session_id = ls.id) as total_students,
               (SELECT COUNT(*) FROM attendance_records WHERE lecture_session_id = ls.id AND status = 'PRESENT') as present_students,
               (SELECT COUNT(*) FROM attendance_records WHERE lecture_session_id = ls.id AND status = 'ABSENT') as absent_students,
               (SELECT COUNT(*) FROM attendance_records WHERE lecture_session_id = ls.id AND status = 'LATE') as late_students
            FROM lecture_sessions ls LEFT JOIN teacher_profiles tp_sub ON ls.substitute_teacher_id = tp_sub.id
            LEFT JOIN users u_sub ON tp_sub.user_id = u_sub.id LEFT JOIN users u_fa ON ls.floor_attender_id = u_fa.id
            LEFT JOIN lecture_concepts lc ON ls.id = lc.lecture_session_id WHERE ls.timetable_entry_id = ? AND ls.date = ?""", [e['id'], date])
        absence = query_one("SELECT * FROM teacher_absences WHERE teacher_id = ? AND date = ? AND status = 'RECORDED'", [e['teacher_id'], date])
        sub = query_one("""SELECT sa.*, u.name as substitute_name FROM substitution_assignments sa JOIN teacher_profiles tp ON sa.substitute_teacher_id = tp.id
            JOIN users u ON tp.user_id = u.id WHERE sa.timetable_entry_id = ? AND sa.date = ?""", [e['id'], date])
        status = session['teacher_status'] if session else ('ABSENT' if absence else 'PENDING')
        lectures.append({'timetableEntry': e, 'session': session or None, 'isAbsent': bool(absence),
                         'substituteAssignment': sub or None, 'computedTeacherStatus': status})
    return {'floor': floor, 'date': date, 'dayOfWeek': dow, 'rooms': rooms, 'stats': {
        'totalClasses': len(scheduled),
        'classesStarted': sum(1 for l in lectures if l['session'] and l['session'].get('teacher_time_in')),
        'classesCompleted': sum(1 for l in lectures if l['session'] and l['session']['finalization_status'] == 'COMPLETED'),
        'attendancePending': sum(1 for l in lectures if not l['session'] or l['session']['finalization_status'] == 'PENDING'),
        'teachersAbsent': sum(1 for l in lectures if l['isAbsent'])}, 'lectures': lectures}


@router.post('/lecture-session', authenticate, require_roles('FLOOR_ATTENDER', 'TEACHER', 'HOD', 'ADMIN'))
def lecture_session(req):
    b = req.body
    g = b.get
    sid = g('id')
    branch, fa = req.user['branch_id'], req.user['id']
    status = g('teacher_status') if g('teacher_status') is not None else 'PRESENT'
    fin = g('finalization_status') if g('finalization_status') is not None else 'PENDING'
    if sid:
        execute("""UPDATE lecture_sessions SET teacher_time_in = COALESCE(?, teacher_time_in), lecture_start_time = COALESCE(?, lecture_start_time),
            lecture_end_time = COALESCE(?, lecture_end_time), teacher_time_out = COALESCE(?, teacher_time_out), teacher_status = COALESCE(?, teacher_status),
            substitute_teacher_id = COALESCE(?, substitute_teacher_id), classroom_photo_url = COALESCE(?, classroom_photo_url),
            recording_url = COALESCE(?, recording_url), floor_attender_id = COALESCE(?, floor_attender_id), remarks = COALESCE(?, remarks),
            finalization_status = COALESCE(?, finalization_status) WHERE id = ?""",
                [g('teacher_time_in'), g('lecture_start_time'), g('lecture_end_time'), g('teacher_time_out'), status, g('substitute_teacher_id'),
                 g('classroom_photo_url'), g('recording_url'), fa, g('remarks'), fin, sid])
    else:
        sid = uid('lec-')
        execute("""INSERT INTO lecture_sessions (id, branch_id, timetable_entry_id, date, academic_year, class_id, section_id, batch_id, subject_id, teacher_id,
            substitute_teacher_id, room_id, floor, scheduled_start, scheduled_end, teacher_time_in, lecture_start_time, lecture_end_time, teacher_time_out,
            teacher_status, classroom_photo_url, recording_url, floor_attender_id, remarks, finalization_status)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                [sid, branch, g('timetable_entry_id'), g('date'), g('academic_year') or '2026-27', g('class_id'), g('section_id'), g('batch_id'),
                 g('subject_id'), g('teacher_id'), g('substitute_teacher_id') or None, g('room_id'), g('floor'), g('scheduled_start'), g('scheduled_end'),
                 g('teacher_time_in'), g('lecture_start_time'), g('lecture_end_time'), g('teacher_time_out'), status,
                 g('classroom_photo_url'), g('recording_url'), fa, g('remarks'), fin])
    if g('chapter') or g('concept') or g('topic_taught'):
        execute("""INSERT INTO lecture_concepts (id, lecture_session_id, chapter, concept, topic_taught) VALUES (?,?,?,?,?)
            ON CONFLICT(lecture_session_id) DO UPDATE SET chapter = EXCLUDED.chapter, concept = EXCLUDED.concept,
            topic_taught = EXCLUDED.topic_taught, updated_at = CURRENT_TIMESTAMP""",
                [uid('lc-'), sid, g('chapter') or '', g('concept') or '', g('topic_taught') or ''])
    log_audit(req, 'LECTURE_SESSION_UPDATED', 'lecture_sessions', sid, {'teacher_time_in': g('teacher_time_in'),
              'lecture_start_time': g('lecture_start_time'), 'teacher_status': status, 'finalization_status': fin})
    return {'success': True, 'message': 'Lecture session recorded successfully.', 'sessionId': sid}


@router.post('/upload-photo', authenticate)
def upload_photo(req):
    f = req.files.get('photo')
    if not f:
        raise HttpError(400, 'No photo uploaded.')
    _, url = save_upload(f[0], 'classroom_photos', 'classroom-')
    return {'success': True, 'photoUrl': url}
