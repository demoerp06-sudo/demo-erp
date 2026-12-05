from core.http import Router, HttpError
from core.db import query, query_one
from core.auth import authenticate

router = Router()


@router.get('/student/missed-classes', authenticate)
def missed(req):
    target = req.query.get('student_id') or req.user.get('student_id')
    if not target:
        raise HttpError(400, 'Student ID required.')
    if req.user['role'] == 'STUDENT' and req.user.get('student_id') != target:
        raise HttpError(403, 'Access denied. You can only view your own missed classes.')
    rows = query("""SELECT ar.status as attendance_status, ar.updated_at as marked_time,
           ls.id as lecture_session_id, ls.date, ls.scheduled_start, ls.scheduled_end, ls.recording_url,
           s.name as subject_name, s.code as subject_code, c.name as class_name, sec.name as section_name, b.name as batch_name,
           r.room_number, u_t.name as teacher_name, lc.chapter, lc.concept, lc.topic_taught
        FROM attendance_records ar JOIN lecture_sessions ls ON ar.lecture_session_id = ls.id
        JOIN subjects s ON ls.subject_id = s.id JOIN classes c ON ls.class_id = c.id JOIN sections sec ON ls.section_id = sec.id
        JOIN batches b ON ls.batch_id = b.id JOIN rooms r ON ls.room_id = r.id JOIN teacher_profiles tp ON ls.teacher_id = tp.id
        JOIN users u_t ON tp.user_id = u_t.id LEFT JOIN lecture_concepts lc ON ls.id = lc.lecture_session_id
        WHERE ar.student_id = ? AND ar.status IN ('ABSENT', 'MEDICAL', 'ON_LEAVE')
        ORDER BY ls.date DESC, ls.scheduled_start DESC""", [target])
    return {'missedClasses': [{**m, 'hasRecording': bool((m.get('recording_url') or '').strip())} for m in rows]}


@router.get('/', authenticate)
def list_lectures(req):
    q = req.query
    sql = """SELECT ls.*, c.name as class_name, sec.name as section_name, b.name as batch_name,
           s.name as subject_name, s.code as subject_code, r.room_number, r.floor as room_floor,
           u_orig.name as original_teacher_name, u_sub.name as substitute_teacher_name, lc.chapter, lc.concept
        FROM lecture_sessions ls JOIN classes c ON ls.class_id = c.id JOIN sections sec ON ls.section_id = sec.id
        JOIN batches b ON ls.batch_id = b.id JOIN subjects s ON ls.subject_id = s.id JOIN rooms r ON ls.room_id = r.id
        JOIN teacher_profiles tp_orig ON ls.teacher_id = tp_orig.id JOIN users u_orig ON tp_orig.user_id = u_orig.id
        LEFT JOIN teacher_profiles tp_sub ON ls.substitute_teacher_id = tp_sub.id LEFT JOIN users u_sub ON tp_sub.user_id = u_sub.id
        LEFT JOIN lecture_concepts lc ON ls.id = lc.lecture_session_id WHERE ls.branch_id = ?"""
    params = [q.get('branch_id') or req.user['branch_id']]
    if q.get('date'):
        sql += ' AND ls.date = ?'; params.append(q['date'])
    if q.get('teacher_id'):
        sql += ' AND (ls.teacher_id = ? OR ls.substitute_teacher_id = ?)'; params += [q['teacher_id']] * 2
    for key in ('subject_id', 'class_id', 'section_id', 'batch_id', 'room_id'):
        if q.get(key):
            sql += f' AND ls.{key} = ?'; params.append(q[key])
    sql += ' ORDER BY ls.date DESC, ls.scheduled_start DESC LIMIT 100'
    return {'lectures': query(sql, params)}


@router.get('/:id', authenticate)
def detail(req):
    id_ = req.params['id']
    lec = query_one("""SELECT ls.*, c.name as class_name, sec.name as section_name, b.name as batch_name,
           s.name as subject_name, s.code as subject_code, r.room_number, r.floor as room_floor,
           u_orig.name as original_teacher_name, tp_orig.employee_id as original_teacher_empid,
           u_sub.name as substitute_teacher_name, tp_sub.employee_id as substitute_teacher_empid,
           u_fa.name as floor_attender_name, u_fa.phone as floor_attender_phone,
           br.name as branch_name, br.code as branch_code, br.city as branch_city, br.principal_name
        FROM lecture_sessions ls JOIN branches br ON ls.branch_id = br.id JOIN classes c ON ls.class_id = c.id
        JOIN sections sec ON ls.section_id = sec.id JOIN batches b ON ls.batch_id = b.id JOIN subjects s ON ls.subject_id = s.id
        JOIN rooms r ON ls.room_id = r.id JOIN teacher_profiles tp_orig ON ls.teacher_id = tp_orig.id
        JOIN users u_orig ON tp_orig.user_id = u_orig.id LEFT JOIN teacher_profiles tp_sub ON ls.substitute_teacher_id = tp_sub.id
        LEFT JOIN users u_sub ON tp_sub.user_id = u_sub.id LEFT JOIN users u_fa ON ls.floor_attender_id = u_fa.id
        WHERE ls.id = ?""", [id_])
    if not lec:
        raise HttpError(404, 'Lecture session record not found.')
    concept = query_one('SELECT * FROM lecture_concepts WHERE lecture_session_id = ?', [id_])
    recs = query("""SELECT ar.*, sp.name as student_name, sp.register_number, sp.photo_url as student_photo, sp.is_hostelite
        FROM attendance_records ar JOIN student_profiles sp ON ar.student_id = sp.id
        WHERE ar.lecture_session_id = ? ORDER BY sp.name ASC""", [id_])
    cnt = lambda s: sum(1 for a in recs if a['status'] == s)  # noqa
    total, present, late = len(recs), cnt('PRESENT'), cnt('LATE')
    return {'lecture': lec,
            'concept': concept or {'chapter': 'Not Specified', 'concept': 'Not Specified', 'topic_taught': 'Not Specified'},
            'attendanceSummary': {'total': total, 'present': present, 'absent': cnt('ABSENT'), 'late': late,
                                  'excused': cnt('EXCUSED'), 'medical': cnt('MEDICAL'), 'onLeave': cnt('ON_LEAVE'),
                                  'attendancePercentage': f'{(present + late) / total * 100:.1f}' if total > 0 else 0},
            'attendanceRecords': recs, 'hasRecording': bool((lec.get('recording_url') or '').strip())}
