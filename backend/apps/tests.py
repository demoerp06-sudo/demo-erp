import json
from core.http import Router, HttpError, uid
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit
from core.uploads import save_upload
from utils.hod_scope import resolve_hod_department_id

router = Router()
EDITORS = ('TEACHER', 'HOD', 'ADMIN', 'PRINCIPAL')
AUTHORS = ('TEACHER', 'HOD', 'ADMIN')


@router.get('/', authenticate)
def list_tests(req):
    q = req.query
    sql = """SELECT t.*, c.name as class_name, b.name as batch_name, s.name as subject_name,
           (SELECT COUNT(*) FROM test_questions WHERE test_id = t.id) as "questionCount",
           (SELECT COUNT(*) FROM test_submissions WHERE test_id = t.id) as "submissionCount"
        FROM tests t JOIN classes c ON t.class_id = c.id JOIN batches b ON t.batch_id = b.id
        LEFT JOIN subjects s ON t.subject_id = s.id WHERE t.branch_id = $1"""
    params = [q.get('branch_id') or req.user['branch_id']]
    for key, col in (('mode', 'mode'), ('class_id', 'class_id'), ('batch_id', 'batch_id'), ('status', 'status')):
        if q.get(key):
            params.append(q[key]); sql += f' AND t.{col} = ${len(params)}'
    dept = resolve_hod_department_id(req)
    if dept:
        params.append(dept); sql += f' AND s.department_id = ${len(params)}'
    sql += ' ORDER BY t.scheduled_date DESC'
    return {'tests': query(sql, params)}


@router.post('/', authenticate, require_roles(*EDITORS))
def create(req):
    b = req.body
    for k in ('title', 'mode', 'class_id', 'batch_id', 'scheduled_date'):
        if not b.get(k):
            raise HttpError(400, 'title, mode, class_id, batch_id and scheduled_date are required.')
    if b['mode'] not in ('ONLINE', 'OFFLINE'):
        raise HttpError(400, 'mode must be ONLINE or OFFLINE.')
    id_ = uid('test-')
    execute("""INSERT INTO tests (id, branch_id, title, mode, class_id, batch_id, subject_id, scheduled_date, start_time, duration_minutes, total_marks, status, created_by)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,'SCHEDULED',$12)""",
            [id_, b.get('branch_id') or req.user['branch_id'], b['title'], b['mode'], b['class_id'], b['batch_id'],
             b.get('subject_id') or None, b['scheduled_date'], b.get('start_time') or None,
             b.get('duration_minutes') or 60, b.get('total_marks') or 100, req.user['id']])
    log_audit(req, 'TEST_CREATED', 'tests', id_, {k: b.get(k) for k in ('title', 'mode', 'class_id', 'batch_id', 'scheduled_date')})
    return {'success': True, 'id': id_, 'message': f"{'Online' if b['mode'] == 'ONLINE' else 'Offline'} test created successfully."}, 201


@router.put('/questions/:qid', authenticate, require_roles(*AUTHORS))
def update_question(req):
    b = req.body
    execute("""UPDATE test_questions SET question_text = COALESCE($1, question_text), option_a = COALESCE($2, option_a),
        option_b = COALESCE($3, option_b), option_c = COALESCE($4, option_c), option_d = COALESCE($5, option_d),
        correct_option = COALESCE($6, correct_option), marks = COALESCE($7, marks) WHERE id = $8""",
            [b.get('question_text'), b.get('option_a'), b.get('option_b'), b.get('option_c'), b.get('option_d'),
             b.get('correct_option'), b.get('marks'), req.params['qid']])
    log_audit(req, 'TEST_QUESTION_UPDATED', 'test_questions', req.params['qid'], {})
    return {'success': True, 'message': 'Question updated successfully.'}


@router.delete('/questions/:qid', authenticate, require_roles(*AUTHORS))
def delete_question(req):
    execute('DELETE FROM test_questions WHERE id = $1', [req.params['qid']])
    log_audit(req, 'TEST_QUESTION_DELETED', 'test_questions', req.params['qid'], {})
    return {'success': True, 'message': 'Question removed successfully.'}


@router.get('/:id', authenticate)
def get_test(req):
    id_ = req.params['id']
    t = query_one("""SELECT t.*, c.name as class_name, b.name as batch_name, s.name as subject_name FROM tests t
        JOIN classes c ON t.class_id = c.id JOIN batches b ON t.batch_id = b.id LEFT JOIN subjects s ON t.subject_id = s.id
        WHERE t.id = $1""", [id_])
    if not t:
        raise HttpError(404, 'Test not found.')
    questions = []
    if t['mode'] == 'ONLINE':
        extra = ', correct_option' if req.user['role'] != 'STUDENT' else ''
        questions = query(f'SELECT id, question_text, option_a, option_b, option_c, option_d, marks, sort_order {extra} FROM test_questions WHERE test_id = $1 ORDER BY sort_order ASC', [id_])
    return {'test': t, 'questions': questions}


@router.put('/:id', authenticate, require_roles(*EDITORS))
def update(req):
    id_, b = req.params['id'], req.body
    if not query_one('SELECT id FROM tests WHERE id = $1', [id_]):
        raise HttpError(404, 'Test not found.')
    execute("""UPDATE tests SET title = COALESCE($1, title), scheduled_date = COALESCE($2, scheduled_date), start_time = COALESCE($3, start_time),
        duration_minutes = COALESCE($4, duration_minutes), total_marks = COALESCE($5, total_marks), status = COALESCE($6, status) WHERE id = $7""",
            [b.get('title'), b.get('scheduled_date'), b.get('start_time'), b.get('duration_minutes'), b.get('total_marks'), b.get('status'), id_])
    log_audit(req, 'TEST_UPDATED', 'tests', id_, {'title': b.get('title'), 'status': b.get('status')})
    return {'success': True, 'message': 'Test updated successfully.'}


@router.delete('/:id', authenticate, require_roles(*EDITORS))
def delete(req):
    execute('DELETE FROM tests WHERE id = $1', [req.params['id']])
    log_audit(req, 'TEST_DELETED', 'tests', req.params['id'], {})
    return {'success': True, 'message': 'Test deleted successfully.'}


@router.post('/:id/upload-paper', authenticate, require_roles(*AUTHORS))
def upload_paper(req):
    f = req.files.get('paper')
    if not f:
        raise HttpError(400, 'paper file is required.')
    _, url = save_upload(f[0], 'question_papers', 'paper-')
    execute('UPDATE tests SET question_paper_url = $1 WHERE id = $2', [url, req.params['id']])
    log_audit(req, 'TEST_PAPER_UPLOADED', 'tests', req.params['id'], {'fileUrl': url})
    return {'success': True, 'fileUrl': url, 'message': 'Question paper uploaded successfully.'}


@router.post('/:id/questions', authenticate, require_roles(*AUTHORS))
def add_question(req):
    id_, b = req.params['id'], req.body
    t = query_one('SELECT mode FROM tests WHERE id = $1', [id_])
    if not t:
        raise HttpError(404, 'Test not found.')
    if t['mode'] != 'ONLINE':
        raise HttpError(400, 'Questions can only be added to ONLINE tests.')
    if not all(b.get(k) for k in ('question_text', 'option_a', 'option_b', 'option_c', 'option_d', 'correct_option')):
        raise HttpError(400, 'question_text, all four options and correct_option are required.')
    if b['correct_option'] not in ('A', 'B', 'C', 'D'):
        raise HttpError(400, 'correct_option must be A, B, C or D.')
    n = int((query_one('SELECT COUNT(*) as count FROM test_questions WHERE test_id = $1', [id_]) or {}).get('count') or 0)
    qid = uid('tq-')
    execute("""INSERT INTO test_questions (id, test_id, question_text, option_a, option_b, option_c, option_d, correct_option, marks, sort_order)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)""",
            [qid, id_, b['question_text'], b['option_a'], b['option_b'], b['option_c'], b['option_d'], b['correct_option'], b.get('marks') or 1, n])
    log_audit(req, 'TEST_QUESTION_ADDED', 'test_questions', qid, {'test_id': id_})
    return {'success': True, 'id': qid, 'message': 'Question added successfully.'}, 201


@router.post('/:id/submit', authenticate)
def submit(req):
    id_, b = req.params['id'], req.body
    sid = b.get('student_id') or req.user.get('student_id')
    answers = b.get('answers')
    if not sid:
        raise HttpError(400, 'student_id is required.')
    if req.user['role'] == 'STUDENT' and req.user.get('student_id') != sid:
        raise HttpError(403, 'Access denied: you can only submit your own test.')
    t = query_one('SELECT * FROM tests WHERE id = $1', [id_])
    if not t:
        raise HttpError(404, 'Test not found.')
    if t['mode'] != 'ONLINE':
        raise HttpError(400, 'Only ONLINE tests accept digital submissions.')
    got = 0
    for q in query('SELECT * FROM test_questions WHERE test_id = $1', [id_]):
        if answers and answers.get(q['id']) == q['correct_option']:
            got += float(q['marks'])
    got = int(got) if float(got).is_integer() else got
    sub_id = uid('tsub-')
    execute("""INSERT INTO test_submissions (id, test_id, student_id, marks_obtained, answers_json, submitted_at)
        VALUES ($1,$2,$3,$4,$5,CURRENT_TIMESTAMP) ON CONFLICT (test_id, student_id) DO UPDATE SET
        marks_obtained = excluded.marks_obtained, answers_json = excluded.answers_json, submitted_at = CURRENT_TIMESTAMP""",
            [sub_id, id_, sid, got, json.dumps(answers or {})])
    log_audit(req, 'TEST_SUBMITTED', 'test_submissions', sub_id, {'test_id': id_, 'student_id': sid, 'marksObtained': got})
    return {'success': True, 'marksObtained': got, 'totalMarks': t['total_marks'], 'message': 'Test submitted and auto-graded successfully.'}


@router.get('/:id/results', authenticate)
def results(req):
    return {'results': query("""SELECT ts.*, sp.name as student_name, sp.register_number FROM test_submissions ts
        JOIN student_profiles sp ON ts.student_id = sp.id WHERE ts.test_id = $1 ORDER BY ts.marks_obtained DESC""", [req.params['id']])}


@router.get('/:id/my-submission', authenticate)
def my_submission(req):
    sid = req.query.get('student_id') or req.user.get('student_id')
    if not sid:
        raise HttpError(400, 'student_id could not be resolved.')
    if req.user['role'] == 'STUDENT' and req.user.get('student_id') != sid:
        raise HttpError(403, 'Access denied: you can only view your own submission.')
    return {'submission': query_one('SELECT * FROM test_submissions WHERE test_id = $1 AND student_id = $2', [req.params['id'], sid]) or None}
