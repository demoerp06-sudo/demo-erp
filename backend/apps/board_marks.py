import math
from core.http import Router, HttpError, uid
from core.db import query, query_one, execute, transaction
from core.auth import authenticate, require_roles
from core.audit import log_audit
from core.uploads import save_upload

router = Router()
EXAM_TYPE = 'Board Exam'
EDIT = ('TEACHER', 'HOD', 'ADMIN', 'PRINCIPAL')
MARK = ('TEACHER', 'HOD', 'ADMIN')


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return float('nan')
    return f


@router.get('/cycles', authenticate)
def cycles(req):
    params = [req.query.get('branch_id') or req.user['branch_id'], EXAM_TYPE]
    sql = 'SELECT * FROM exams WHERE branch_id = $1 AND exam_type = $2'
    if req.query.get('academic_year'):
        params.append(req.query['academic_year']); sql += f' AND academic_year = ${len(params)}'
    return {'cycles': query(sql + ' ORDER BY start_date DESC', params)}


@router.post('/cycles', authenticate, require_roles(*EDIT))
def create_cycle(req):
    b = req.body
    if not all(b.get(k) for k in ('name', 'academic_year', 'start_date', 'end_date')):
        raise HttpError(400, 'name (e.g. "Cycle 1"), academic_year, start_date and end_date are required.')
    id_ = uid('exam-board-')
    execute('INSERT INTO exams (id, branch_id, name, exam_type, academic_year, start_date, end_date) VALUES ($1,$2,$3,$4,$5,$6,$7)',
            [id_, b.get('branch_id') or req.user['branch_id'], b['name'], EXAM_TYPE, b['academic_year'], b['start_date'], b['end_date']])
    log_audit(req, 'BOARD_CYCLE_CREATED', 'exams', id_, {'name': b['name'], 'academic_year': b['academic_year']})
    return {'success': True, 'id': id_, 'message': 'Board exam cycle created successfully.'}, 201


@router.put('/cycles/:examId', authenticate, require_roles(*EDIT))
def update_cycle(req):
    b = req.body
    if not b.get('name') or not str(b['name']).strip() or not b.get('start_date') or not b.get('end_date'):
        raise HttpError(400, 'name, start_date and end_date are required.')
    if str(b['end_date']) < str(b['start_date']):
        raise HttpError(400, 'End date cannot be before the start date.')
    execute('UPDATE exams SET name = $1, academic_year = COALESCE($2, academic_year), start_date = $3, end_date = $4 WHERE id = $5 AND exam_type = $6',
            [str(b['name']).strip(), b.get('academic_year') or None, b['start_date'], b['end_date'], req.params['examId'], EXAM_TYPE])
    log_audit(req, 'BOARD_CYCLE_UPDATED', 'exams', req.params['examId'], {'name': b['name'], 'start_date': b['start_date'], 'end_date': b['end_date']})
    return {'success': True}


@router.put('/cycles/:examId/subjects/:id', authenticate, require_roles(*MARK))
def update_cycle_subject(req):
    b = req.body
    execute('UPDATE exam_subjects SET max_marks = COALESCE($1, max_marks), passing_marks = COALESCE($2, passing_marks), exam_date = $3 WHERE id = $4 AND exam_id = $5',
            [b.get('max_marks') or None, b.get('passing_marks') or None, b.get('exam_date') or None, req.params['id'], req.params['examId']])
    log_audit(req, 'BOARD_CYCLE_SUBJECT_UPDATED', 'exam_subjects', req.params['id'], {'exam_date': b.get('exam_date'), 'max_marks': b.get('max_marks')})
    return {'success': True}


@router.get('/cycles/:examId/subjects', authenticate)
def cycle_subjects(req):
    return {'subjects': query("""SELECT es.*, s.name as subject_name, s.code as subject_code, c.name as class_name FROM exam_subjects es
        JOIN subjects s ON es.subject_id = s.id JOIN classes c ON es.class_id = c.id WHERE es.exam_id = $1 ORDER BY s.name ASC""", [req.params['examId']])}


@router.post('/cycles/:examId/subjects', authenticate, require_roles(*MARK))
def add_cycle_subject(req):
    b = req.body
    if not b.get('subject_id') or not b.get('class_id'):
        raise HttpError(400, 'subject_id and class_id are required.')
    id_ = uid('es-board-')
    execute('INSERT INTO exam_subjects (id, exam_id, subject_id, class_id, max_marks, passing_marks, exam_date) VALUES ($1,$2,$3,$4,$5,$6,$7)',
            [id_, req.params['examId'], b['subject_id'], b['class_id'], b.get('max_marks') or 100, b.get('passing_marks') or 35, b.get('exam_date') or None])
    log_audit(req, 'BOARD_CYCLE_SUBJECT_ADDED', 'exam_subjects', id_, {'examId': req.params['examId'], 'subject_id': b['subject_id'], 'class_id': b['class_id']})
    return {'success': True, 'id': id_, 'message': 'Subject added to cycle successfully.'}, 201


@router.get('/entry/:examSubjectId', authenticate, require_roles(*MARK))
def entry_get(req):
    esid = req.params['examSubjectId']
    es = query_one("""SELECT es.*, s.name as subject_name, c.name as class_name, e.name as exam_name FROM exam_subjects es
        JOIN subjects s ON es.subject_id = s.id JOIN classes c ON es.class_id = c.id JOIN exams e ON es.exam_id = e.id WHERE es.id = $1""", [esid])
    if not es:
        raise HttpError(404, 'Cycle subject not found.')
    params, scope = [esid, es['class_id']], ''
    if req.query.get('section_id'):
        params.append(req.query['section_id']); scope += f' AND sp.section_id = ${len(params)}'
    if req.query.get('batch_id'):
        params.append(req.query['batch_id']); scope += f' AND sp.batch_id = ${len(params)}'
    students = query(f"""SELECT sp.id as student_id, sp.register_number, sp.name, sec.name as section_name, b.name as batch_name,
           sm.id as marks_id, sm.marks_obtained, sm.grade, sm.teacher_remarks, ep.file_url as evaluated_paper_url
        FROM student_profiles sp JOIN sections sec ON sp.section_id = sec.id LEFT JOIN batches b ON sp.batch_id = b.id
        LEFT JOIN student_marks sm ON sm.exam_subject_id = $1 AND sm.student_id = sp.id
        LEFT JOIN evaluated_papers ep ON ep.exam_subject_id = $1 AND ep.student_id = sp.id
        WHERE sp.class_id = $2 AND sp.is_active = 1{scope} ORDER BY sp.register_number ASC, sp.name ASC""", params)
    return {'examSubject': es, 'students': students}


@router.post('/entry/:examSubjectId', authenticate, require_roles(*MARK))
def entry_save(req):
    esid, records = req.params['examSubjectId'], req.body.get('records')
    if not isinstance(records, list) or not records:
        raise HttpError(400, 'records array is required.')
    with transaction() as tx:
        for r in records:
            tx.execute("""INSERT INTO student_marks (id, exam_subject_id, student_id, marks_obtained, grade, teacher_remarks) VALUES ($1,$2,$3,$4,$5,$6)
                ON CONFLICT (exam_subject_id, student_id) DO UPDATE SET marks_obtained = excluded.marks_obtained, grade = excluded.grade,
                teacher_remarks = excluded.teacher_remarks""",
                       [uid('sm-'), esid, r.get('student_id'), r.get('marks_obtained'), r.get('grade') or None, r.get('teacher_remarks') or None])
        for row in tx.query('SELECT sm.id, RANK() OVER (ORDER BY sm.marks_obtained DESC) as class_rank FROM student_marks sm WHERE sm.exam_subject_id = $1', [esid]):
            tx.execute('UPDATE student_marks SET rank_in_class = $1 WHERE id = $2', [row['class_rank'], row['id']])
    es = query_one('SELECT class_id FROM exam_subjects WHERE id = $1', [esid])
    log_audit(req, 'BOARD_MARKS_SAVED', 'student_marks', esid, {'count': len(records), 'class_id': es['class_id'] if es else None})
    return {'success': True, 'message': 'Board marks saved successfully.'}


@router.get('/scope', authenticate)
def scope(req):
    return {'scope': query("""SELECT sp.class_id, sp.section_id, sp.batch_id, COUNT(*)::int AS students FROM student_profiles sp
        JOIN classes c ON c.id = sp.class_id WHERE c.branch_id = $1 AND sp.is_active = 1 GROUP BY sp.class_id, sp.section_id, sp.batch_id""",
                           [req.query.get('branch_id') or req.user['branch_id']])}


@router.post('/setup', authenticate, require_roles(*MARK))
def setup(req):
    b = req.body
    name = str(b.get('exam_name') or '').strip()
    mx = _num(b.get('max_marks'))
    pm = b.get('passing_marks')
    ps = _num(pm if pm is not None else 35)
    if not name or not b.get('subject_id') or not b.get('class_id') or not b.get('exam_date'):
        raise HttpError(400, 'Exam name, date, subject and class are required.')
    if not math.isfinite(mx) or mx <= 0:
        raise HttpError(400, 'Max marks must be a number above zero.')
    if not math.isfinite(ps) or ps < 0 or ps > mx:
        raise HttpError(400, 'Passing marks must be between 0 and the max marks.')
    branch = b.get('branch_id') or req.user['branch_id']
    mx = int(mx) if mx.is_integer() else mx
    ps = int(ps) if ps.is_integer() else ps
    with transaction() as tx:
        ex = tx.query_one('SELECT id, start_date, end_date FROM exams WHERE branch_id = $1 AND exam_type = $2 AND LOWER(name) = LOWER($3) ORDER BY start_date DESC LIMIT 1',
                          [branch, EXAM_TYPE, name])
        if not ex:
            eid = uid('exam-board-')
            tx.execute('INSERT INTO exams (id, branch_id, name, exam_type, academic_year, start_date, end_date) VALUES ($1,$2,$3,$4,$5,$6,$6)',
                       [eid, branch, name, EXAM_TYPE, b.get('academic_year') or '2026-27', b['exam_date']])
        else:
            eid = ex['id']
            tx.execute('UPDATE exams SET start_date = LEAST(start_date, $2::text), end_date = GREATEST(end_date, $2::text) WHERE id = $1', [eid, b['exam_date']])
        es = tx.query_one('SELECT id FROM exam_subjects WHERE exam_id = $1 AND subject_id = $2 AND class_id = $3', [eid, b['subject_id'], b['class_id']])
        if es:
            esid = es['id']
            tx.execute('UPDATE exam_subjects SET max_marks = $2, passing_marks = $3, exam_date = $4 WHERE id = $1', [esid, mx, ps, b['exam_date']])
        else:
            esid = uid('es-board-')
            tx.execute('INSERT INTO exam_subjects (id, exam_id, subject_id, class_id, max_marks, passing_marks, exam_date) VALUES ($1,$2,$3,$4,$5,$6,$7)',
                       [esid, eid, b['subject_id'], b['class_id'], mx, ps, b['exam_date']])
    log_audit(req, 'BOARD_EXAM_SETUP', 'exam_subjects', esid, {'exam_name': name, 'class_id': b['class_id'], 'subject_id': b['subject_id']})
    return {'success': True, 'examId': eid, 'examSubjectId': esid}


@router.post('/entry/:examSubjectId/:studentId/upload-paper', authenticate, require_roles(*MARK))
def upload_paper(req):
    f = req.files.get('paper')
    if not f:
        raise HttpError(400, 'paper file is required.')
    _, url = save_upload(f[0], 'evaluated_papers', 'board-paper-')
    id_ = uid('ep-board-')
    execute("""INSERT INTO evaluated_papers (id, student_id, exam_subject_id, file_url, uploaded_by, uploaded_at) VALUES ($1,$2,$3,$4,$5,CURRENT_TIMESTAMP)
        ON CONFLICT (student_id, exam_subject_id) DO UPDATE SET file_url = excluded.file_url, uploaded_by = excluded.uploaded_by, uploaded_at = CURRENT_TIMESTAMP""",
            [id_, req.params['studentId'], req.params['examSubjectId'], url, req.user['id']])
    log_audit(req, 'BOARD_EVALUATED_PAPER_UPLOADED', 'evaluated_papers', id_, {'studentId': req.params['studentId'], 'examSubjectId': req.params['examSubjectId']})
    return {'success': True, 'fileUrl': url, 'message': 'Evaluated paper uploaded successfully.'}


@router.get('/class/:classId/cycle/:examId', authenticate)
def class_cycle(req):
    cid, eid = req.params['classId'], req.params['examId']
    subjects = query("""SELECT es.id as exam_subject_id, s.name as subject_name, s.code as subject_code, es.max_marks
        FROM exam_subjects es JOIN subjects s ON es.subject_id = s.id WHERE es.exam_id = $1 AND es.class_id = $2 ORDER BY s.name ASC""", [eid, cid])
    students = query("""SELECT sp.id, sp.register_number, sp.name, sec.name as section_name FROM student_profiles sp
        JOIN sections sec ON sp.section_id = sec.id WHERE sp.class_id = $1 ORDER BY sec.name ASC, sp.name ASC""", [cid])
    marks = {}
    ids = [s['exam_subject_id'] for s in subjects]
    if ids:
        for m in query('SELECT exam_subject_id, student_id, marks_obtained FROM student_marks WHERE exam_subject_id = ANY($1)', [ids]):
            marks[(m['exam_subject_id'], m['student_id'])] = m['marks_obtained']
    grid = []
    for st in students:
        sm = []
        for sj in subjects:
            m = marks.get((sj['exam_subject_id'], st['id']))
            sm.append({'subject': sj['subject_name'], 'marks_obtained': float(m) if m is not None else None, 'max_marks': float(sj['max_marks'])})
        att = [x for x in sm if x['marks_obtained'] is not None]
        to, tm = sum(x['marks_obtained'] for x in att), sum(x['max_marks'] for x in att)
        grid.append({**st, 'subjectMarks': sm, 'totalObtained': to, 'totalMax': tm, 'percentage': round(to / tm * 100, 2) if tm > 0 else 0})
    grid.sort(key=lambda r: -r['totalObtained'])
    for i, r in enumerate(grid):
        r['classRank'] = i + 1
    return {'subjects': subjects, 'grid': grid}
