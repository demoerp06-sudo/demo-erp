"""Reports - port of routes/reports.ts."""
from core.http import Router, HttpError, uid, js_num
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit
from core.uploads import save_upload
from utils.hod_scope import resolve_hod_department_id

router = Router()


def n(v):
    """Number(v || 0) with JS-style integer output."""
    r = js_num(v if v not in (None, '') else 0)
    return 0 if r is None else r


def r2(x, d=2):
    return js_num(round(x + 0.0, d))


@router.get('/exams', authenticate)
def exams(req):
    branch_id = req.query.get('branch_id') or req.user['branch_id']
    hod = resolve_hod_department_id(req)
    sql, params = 'SELECT * FROM exams WHERE branch_id = ?', [branch_id]
    if hod:
        sql = """SELECT DISTINCT e.* FROM exams e JOIN exam_subjects es ON es.exam_id = e.id
          JOIN subjects s ON es.subject_id = s.id WHERE e.branch_id = ? AND s.department_id = ?"""
        params.append(hod)
    sql += ' ORDER BY e.start_date DESC' if hod else ' ORDER BY start_date DESC'
    es_sql = """SELECT es.*, s.name as subject_name, s.code as subject_code, c.name as class_name
      FROM exam_subjects es JOIN exams e ON es.exam_id = e.id JOIN subjects s ON es.subject_id = s.id
      JOIN classes c ON es.class_id = c.id WHERE e.branch_id = ?"""
    es_params = [branch_id]
    if hod:
        es_sql += ' AND s.department_id = ?'; es_params.append(hod)
    es_sql += ' ORDER BY es.exam_date ASC'
    return {'exams': query(sql, params), 'examSubjects': query(es_sql, es_params)}


@router.post('/generate', authenticate)
def generate(req):
    b = req.body
    student_id, exam_id = b.get('student_id'), b.get('exam_id')
    subject_ids = b.get('subject_ids')
    report_type = b.get('report_type') or 'DETAILED'
    if not student_id or not exam_id:
        raise HttpError(400, 'student_id and exam_id are required.')
    u = req.user
    if u['role'] == 'STUDENT' and u.get('student_id') != student_id:
        raise HttpError(403, 'Access denied: You can only generate your own report card.')
    if u['role'] == 'PARENT':
        if not query_one('SELECT id FROM student_profiles WHERE parent_user_id = ? AND id = ?', [u['id'], student_id]):
            raise HttpError(403, "Access denied: You can only generate your own child's report card.")
    student = query_one("""SELECT sp.*, c.name as class_name, sec.name as section_name, b.name as batch_name,
           br.name as college_name, br.address as college_address, br.phone as college_phone,
           br.email as college_email, br.principal_name, br.city as college_city
      FROM student_profiles sp JOIN classes c ON sp.class_id = c.id JOIN sections sec ON sp.section_id = sec.id
      JOIN batches b ON sp.batch_id = b.id JOIN branches br ON sp.branch_id = br.id WHERE sp.id = ?""", [student_id])
    if not student:
        raise HttpError(404, 'Student not found.')
    exam = query_one('SELECT * FROM exams WHERE id = ?', [exam_id])
    if not exam:
        raise HttpError(404, 'Exam not found.')
    mq = """SELECT sm.*, es.max_marks, es.passing_marks, es.exam_date, s.id as subject_id, s.name as subject_name,
           s.code as subject_code, ep.file_url as evaluated_paper_url
      FROM student_marks sm JOIN exam_subjects es ON sm.exam_subject_id = es.id JOIN subjects s ON es.subject_id = s.id
      LEFT JOIN evaluated_papers ep ON ep.student_id = sm.student_id AND ep.exam_subject_id = es.id
      WHERE es.exam_id = ? AND sm.student_id = ?"""
    mp = [exam_id, student_id]
    if isinstance(subject_ids, list) and subject_ids and 'ALL' not in subject_ids:
        mq += f" AND s.id IN ({','.join('?' for _ in subject_ids)})"; mp.extend(subject_ids)
    mq += ' ORDER BY s.name ASC'
    marks = query(mq, mp)
    tmax = sum(n(m['max_marks']) for m in marks)
    tobt = sum(n(m['marks_obtained']) for m in marks)
    pct = float(f'{tobt / tmax * 100:.2f}') if tmax > 0 else 0
    grade = 'F'
    for lim, g in ((90, 'A+ (Distinction)'), (80, 'A (First Class with Distinction)'), (70, 'B+ (First Class)'), (60, 'B (Second Class)'), (50, 'C (Pass Class)')):
        if pct >= lim:
            grade = g
            break
    att = query_one("""SELECT COUNT(*) as total_lectures,
        COALESCE(SUM(CASE WHEN ar.status = 'PRESENT' THEN 1 ELSE 0 END), 0) as present_count,
        COALESCE(SUM(CASE WHEN ar.status = 'ABSENT' THEN 1 ELSE 0 END), 0) as absent_count,
        COALESCE(SUM(CASE WHEN ar.status = 'LATE' THEN 1 ELSE 0 END), 0) as late_count
      FROM attendance_records ar JOIN lecture_sessions ls ON ar.lecture_session_id = ls.id WHERE ar.student_id = ?""", [student_id])
    tl = n(att and att['total_lectures'])
    att_pct = f"{(n(att and att['present_count']) + n(att and att['late_count'])) / tl * 100:.1f}" if tl > 0 else '0.0'

    def rank(col):
        rows = query(f"""SELECT sp.id as student_id, COALESCE(SUM(sm.marks_obtained), 0) as total FROM student_profiles sp
          JOIN student_marks sm ON sm.student_id = sp.id JOIN exam_subjects es ON sm.exam_subject_id = es.id
          WHERE es.exam_id = ? AND sp.{col} = ? GROUP BY sp.id""", [exam_id, student[col]])
        me = next((r for r in rows if r['student_id'] == student_id), None)
        return sum(1 for r in rows if n(r['total']) > n(me['total'])) + 1 if me else None
    remarks = query_one('SELECT * FROM exam_remarks WHERE student_id = ? AND exam_id = ?', [student_id, exam_id])
    hist = query("""SELECT DISTINCT e.id as exam_id, e.name as exam_name, e.exam_type, e.academic_year, e.start_date,
        (SELECT SUM(sm2.marks_obtained) FROM student_marks sm2 JOIN exam_subjects es2 ON sm2.exam_subject_id = es2.id WHERE es2.exam_id = e.id AND sm2.student_id = ?) as total_obtained,
        (SELECT SUM(es2.max_marks) FROM student_marks sm2 JOIN exam_subjects es2 ON sm2.exam_subject_id = es2.id WHERE es2.exam_id = e.id AND sm2.student_id = ?) as total_max
      FROM exams e JOIN exam_subjects es ON e.id = es.exam_id JOIN student_marks sm ON sm.exam_subject_id = es.id
      WHERE sm.student_id = ? ORDER BY e.start_date DESC""", [student_id] * 3)
    log_audit(req, 'REPORT_CARD_GENERATED', 'report_cards', student_id,
              {'student': student['name'], 'exam': exam['name'], 'percentage': js_num(pct)})
    return {'student': student, 'exam': exam, 'reportType': report_type, 'subjects': marks,
            'summary': {'totalMaxMarks': tmax, 'totalObtainedMarks': tobt, 'overallPercentage': js_num(pct), 'overallGrade': grade,
                        'classRank': rank('class_id'), 'batchRank': rank('batch_id'),
                        'attendancePercentage': f'{att_pct}%', 'attendanceSummary': att},
            'remarks': remarks or None, 'examHistory': hist}


@router.post('/bulk-generate', authenticate, require_roles('TEACHER', 'HOD', 'PRINCIPAL', 'ADMIN'))
def bulk_generate(req):
    b = req.body
    exam_id = b.get('exam_id')
    if not exam_id:
        raise HttpError(400, 'exam_id is required.')
    sql, params = 'SELECT id, name, register_number FROM student_profiles WHERE 1=1', []
    ids = b.get('student_ids')
    if isinstance(ids, list) and ids:
        sql += f" AND id IN ({','.join('?' for _ in ids)})"; params.extend(ids)
    else:
        for k in ('class_id', 'section_id', 'batch_id'):
            if b.get(k):
                sql += f' AND {k} = ?'; params.append(b[k])
    sql += ' ORDER BY name ASC'
    students = query(sql, params)
    log_audit(req, 'BULK_REPORT_GENERATED', 'exams', exam_id,
              {'studentCount': len(students), 'class_id': b.get('class_id'), 'section_id': b.get('section_id'), 'batch_id': b.get('batch_id')})
    return {'examId': exam_id, 'totalStudents': len(students), 'students': students}


@router.get('/evaluated-paper/:studentId/:examSubjectId', authenticate)
def evaluated_paper(req):
    sid, esid = req.params['studentId'], req.params['examSubjectId']
    if req.user['role'] == 'STUDENT' and req.user.get('student_id') != sid:
        raise HttpError(403, 'Access denied. You can only view your own evaluated papers.')
    paper = query_one("""SELECT ep.*, s.name as subject_name, e.name as exam_name, sp.name as student_name, sp.register_number
      FROM evaluated_papers ep JOIN exam_subjects es ON ep.exam_subject_id = es.id JOIN subjects s ON es.subject_id = s.id
      JOIN exams e ON es.exam_id = e.id JOIN student_profiles sp ON ep.student_id = sp.id
      WHERE ep.student_id = ? AND ep.exam_subject_id = ?""", [sid, esid])
    if not paper:
        raise HttpError(404, 'Evaluated paper document not found for this exam subject.')
    return {'paper': paper}


@router.post('/evaluated-paper/upload', authenticate, require_roles('TEACHER', 'HOD', 'ADMIN'))
def evaluated_upload(req):
    b = req.body
    files = req.files.get('paper') or []
    if not files or not b.get('student_id') or not b.get('exam_subject_id'):
        raise HttpError(400, 'Paper file, student_id, and exam_subject_id are required.')
    _, url = save_upload(files[0], 'evaluated_papers', 'paper-')
    pid = uid('ep-')
    execute("""INSERT INTO evaluated_papers (id, student_id, exam_subject_id, file_url, uploaded_by, uploaded_at)
      VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP) ON CONFLICT(student_id, exam_subject_id) DO UPDATE SET
      file_url = EXCLUDED.file_url, uploaded_by = EXCLUDED.uploaded_by, uploaded_at = CURRENT_TIMESTAMP""",
            [pid, b['student_id'], b['exam_subject_id'], url, req.user['id']])
    log_audit(req, 'EVALUATED_PAPER_UPLOADED', 'evaluated_papers', pid,
              {'student_id': b['student_id'], 'exam_subject_id': b['exam_subject_id'], 'fileUrl': url})
    return {'success': True, 'message': 'Evaluated paper uploaded successfully.', 'fileUrl': url}


@router.get('/exam/:examId/summary', authenticate)
def exam_summary(req):
    exam_id = req.params['examId']
    branch_id = req.query.get('branch_id') or req.user['branch_id']
    hod = resolve_hod_department_id(req)
    exam = query_one('SELECT * FROM exams WHERE id = ? AND branch_id = ?', [exam_id, branch_id])
    if not exam:
        raise HttpError(404, 'Exam not found for this branch.')
    sql = """SELECT es.id as exam_subject_id, s.id as subject_id, s.name as subject_name, s.code as subject_code,
           c.name as class_name, es.max_marks, es.passing_marks, COUNT(sm.id) as entered_count,
           COALESCE(AVG(sm.marks_obtained), 0) as average_marks,
           COALESCE(SUM(CASE WHEN sm.marks_obtained >= es.passing_marks THEN 1 ELSE 0 END), 0) as passed_count
      FROM exam_subjects es JOIN subjects s ON es.subject_id = s.id JOIN classes c ON es.class_id = c.id
      LEFT JOIN student_marks sm ON sm.exam_subject_id = es.id WHERE es.exam_id = ?"""
    params = [exam_id]
    if hod:
        sql += ' AND s.department_id = ?'; params.append(hod)
    sql += ' GROUP BY es.id, s.id, s.name, s.code, c.name, es.max_marks, es.passing_marks ORDER BY s.name ASC'
    subj_rows = query(sql, params)
    ssql = """SELECT sm.student_id, SUM(sm.marks_obtained) as total_obtained, SUM(es.max_marks) as total_max,
           MIN(CASE WHEN sm.marks_obtained >= es.passing_marks THEN 1 ELSE 0 END) as all_passed
      FROM student_marks sm JOIN exam_subjects es ON sm.exam_subject_id = es.id JOIN subjects s ON es.subject_id = s.id
      WHERE es.exam_id = ?"""
    sp = [exam_id]
    if hod:
        ssql += ' AND s.department_id = ?'; sp.append(hod)
    ssql += ' GROUP BY sm.student_id'
    stu = query(ssql, sp)
    total = len(stu)
    pct_sum = dist = passed = 0
    for r in stu:
        mx, ob = n(r['total_max']), n(r['total_obtained'])
        p = ob / mx * 100 if mx > 0 else 0
        pct_sum += p
        if p >= 85: dist += 1
        if n(r['all_passed']) == 1: passed += 1
    subjects = []
    for row in subj_rows:
        cnt, ps = n(row['entered_count']), n(row['passed_count'])
        subjects.append({'exam_subject_id': row['exam_subject_id'], 'subject_id': row['subject_id'], 'name': row['subject_name'],
                         'code': row['subject_code'], 'className': row['class_name'], 'maxMarks': n(row['max_marks']),
                         'passMarks': n(row['passing_marks']), 'enteredCount': cnt,
                         'averageMarks': js_num(float(f"{float(row['average_marks']):.1f}")) if cnt > 0 else 0,
                         'passRate': f'{js_round(ps / cnt * 100)}%' if cnt > 0 else '0%'})
    return {'exam': exam, 'totalStudents': total, 'averageMarks': f'{pct_sum / total:.1f}%' if total > 0 else '0%',
            'distinctionCount': dist, 'passRate': f'{js_round(passed / total * 100)}%' if total > 0 else '0%', 'subjects': subjects}


def js_round(x):
    import math
    return int(math.floor(x + 0.5))


@router.get('/attendance-summary', authenticate)
def attendance_summary(req):
    branch_id = req.query.get('branch_id') or req.user['branch_id']
    hod = resolve_hod_department_id(req)
    sql = """SELECT COUNT(*) as total, COALESCE(SUM(CASE WHEN ar.status IN ('PRESENT', 'LATE') THEN 1 ELSE 0 END), 0) as present_count,
        COALESCE(SUM(CASE WHEN ar.status = 'ABSENT' THEN 1 ELSE 0 END), 0) as absent_count
      FROM attendance_records ar JOIN lecture_sessions ls ON ar.lecture_session_id = ls.id
      JOIN subjects s ON ls.subject_id = s.id WHERE ls.branch_id = ?"""
    params = [branch_id]
    if hod:
        sql += ' AND s.department_id = ?'; params.append(hod)
    lec = query_one(sql, params) or {}
    lt, lp, la = n(lec.get('total')), n(lec.get('present_count')), n(lec.get('absent_count'))
    h = query_one("""SELECT COUNT(*) as total, COALESCE(SUM(CASE WHEN ha.status = 'PRESENT' THEN 1 ELSE 0 END), 0) as present_count,
        COALESCE(SUM(CASE WHEN ha.status = 'OUTPASS' THEN 1 ELSE 0 END), 0) as outpass_count
      FROM hostel_attendance ha JOIN hostel_rooms hr ON ha.room_id = hr.id JOIN hostel_blocks hb ON hr.block_id = hb.id
      JOIN hostels h ON hb.hostel_id = h.id WHERE h.branch_id = ?""", [branch_id]) or {}
    ht, hp, ho = n(h.get('total')), n(h.get('present_count')), n(h.get('outpass_count'))
    e = query_one("""SELECT COUNT(*) as total, COALESCE(SUM(CASE WHEN esa.status IN ('PRESENT', 'LATE') THEN 1 ELSE 0 END), 0) as present_count
      FROM evening_study_attendance esa JOIN evening_study_sessions ess ON esa.session_id = ess.id WHERE ess.branch_id = ?""", [branch_id]) or {}
    et, ep = n(e.get('total')), n(e.get('present_count'))
    csql = """SELECT c.id as class_id, c.name as class_name, sec.id as section_id, sec.name as section_name, b.name as batch_name,
        COUNT(*) as total, COALESCE(SUM(CASE WHEN ar.status IN ('PRESENT', 'LATE') THEN 1 ELSE 0 END), 0) as present_count
      FROM attendance_records ar JOIN lecture_sessions ls ON ar.lecture_session_id = ls.id JOIN subjects s ON ls.subject_id = s.id
      JOIN classes c ON ls.class_id = c.id JOIN sections sec ON ls.section_id = sec.id JOIN batches b ON ls.batch_id = b.id
      WHERE ls.branch_id = ?"""
    cp = [branch_id]
    if hod:
        csql += ' AND s.department_id = ?'; cp.append(hod)
    csql += ' GROUP BY c.id, c.name, sec.id, sec.name, b.name ORDER BY c.name ASC, sec.name ASC'

    def p1(a, t):
        return js_num(float(f'{a / t * 100:.1f}')) if t > 0 else 0
    comp = []
    for r in query(csql, cp):
        t, p = n(r['total']), n(r['present_count'])
        comp.append({'label': f"{r['class_name']} Section {r['section_name']} ({r['batch_name']})", 'total': t, 'present': p,
                     'rate': js_round(p / t * 100) if t > 0 else 0})
    return {'campusAttendance': {'total': lt, 'present': lp, 'absent': la, 'percentage': p1(lp, lt)},
            'hostelRollCall': {'total': ht, 'present': hp, 'outpassCount': ho, 'percentage': p1(hp, ht)},
            'eveningStudy': {'total': et, 'present': ep, 'percentage': p1(ep, et)}, 'classCompliance': comp}


@router.get('/leaderboard', authenticate)
def leaderboard(req):
    q = req.query
    branch_id = q.get('branch_id') or req.user['branch_id']
    hod = resolve_hod_department_id(req)
    sql = """SELECT sp.id as student_id, sp.name, sp.register_number, sp.photo_url, sp.class_id, c.name as class_name,
           sp.section_id, sec.name as section_name, sp.batch_id, b.name as batch_name,
           COUNT(DISTINCT es.exam_id) as exams_count, SUM(sm.marks_obtained) as total_obtained, SUM(es.max_marks) as total_max
      FROM student_profiles sp JOIN classes c ON sp.class_id = c.id JOIN sections sec ON sp.section_id = sec.id
      JOIN batches b ON sp.batch_id = b.id JOIN student_marks sm ON sm.student_id = sp.id
      JOIN exam_subjects es ON sm.exam_subject_id = es.id JOIN subjects s ON es.subject_id = s.id
      WHERE sp.branch_id = ? AND sp.is_active = 1"""
    params = [branch_id]
    for k, col in (('class_id', 'sp.class_id'), ('section_id', 'sp.section_id'), ('batch_id', 'sp.batch_id'), ('exam_id', 'es.exam_id')):
        if q.get(k):
            sql += f' AND {col} = ?'; params.append(q[k])
    if hod:
        sql += ' AND s.department_id = ?'; params.append(hod)
    sql += """ GROUP BY sp.id, sp.name, sp.register_number, sp.photo_url, sp.class_id, c.name, sp.section_id, sec.name, sp.batch_id, b.name"""
    rows = []
    for r in query(sql, params):
        ob, mx = n(r['total_obtained']), n(r['total_max'])
        rows.append({'student_id': r['student_id'], 'name': r['name'], 'register_number': r['register_number'], 'photo_url': r['photo_url'],
                     'class_id': r['class_id'], 'class_name': r['class_name'], 'section_id': r['section_id'], 'section_name': r['section_name'],
                     'batch_id': r['batch_id'], 'batch_name': r['batch_name'], 'exams_count': n(r['exams_count']),
                     'total_obtained': ob, 'total_max': mx, 'percentage': js_num(float(f'{ob / mx * 100:.2f}')) if mx > 0 else 0})
    rows.sort(key=lambda r: (-r['percentage'], -r['total_obtained']))
    return {'leaderboard': [{**r, 'rank': i + 1} for i, r in enumerate(rows)]}
