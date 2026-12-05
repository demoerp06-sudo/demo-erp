import secrets
import bcrypt
from core.http import Router, HttpError, uid
from core.db import query, query_one, execute, transaction
from core.auth import authenticate, require_roles
from core.audit import log_audit
from core.uploads import save_upload

router = Router()
DOC_TYPES = ['AADHAR', 'STUDY_CERTIFICATE', 'SSLC_MARKS_CARD', 'TC', 'CASTE_INCOME_CERTIFICATE', 'EWS', 'PWD']
COMPETITIVE = ['NEET Test', 'JEE Test', 'KCET Test']
PROFILE_SQL = """SELECT sp.*, c.name as class_name, sec.name as section_name, b.name as batch_name, br.name as branch_name
    FROM student_profiles sp JOIN classes c ON sp.class_id = c.id JOIN sections sec ON sp.section_id = sec.id
    JOIN batches b ON sp.batch_id = b.id JOIN branches br ON sp.branch_id = br.id WHERE sp.id = $1"""


def compute_exam_ranks(exam_id, student_id):
    row = query_one("""
    WITH totals AS (
      SELECT sm.student_id, sp.section_id, sp.class_id, sp.batch_id,
             SUM(sm.marks_obtained) as total_obtained, SUM(es.max_marks) as total_max
      FROM student_marks sm JOIN exam_subjects es ON sm.exam_subject_id = es.id
      JOIN student_profiles sp ON sm.student_id = sp.id
      WHERE es.exam_id = $1 GROUP BY sm.student_id, sp.section_id, sp.class_id, sp.batch_id
    ), ranked AS (
      SELECT *, RANK() OVER (PARTITION BY class_id ORDER BY total_obtained DESC) as overall_rank,
                RANK() OVER (PARTITION BY section_id ORDER BY total_obtained DESC) as section_rank
      FROM totals)
    SELECT * FROM ranked WHERE student_id = $2""", [exam_id, student_id])
    if not row:
        return {'total_obtained': 0, 'total_max': 0, 'percentage': 0, 'overall_rank': None, 'section_rank': None}
    to, tm = float(row['total_obtained']), float(row['total_max'])
    to = int(to) if to.is_integer() else to
    tm = int(tm) if tm.is_integer() else tm
    return {'total_obtained': to, 'total_max': tm, 'percentage': round(to / tm * 100, 2) if tm > 0 else 0,
            'overall_rank': row['overall_rank'], 'section_rank': row['section_rank']}


def _exam_list(sql, params, student_id):
    exams = query(sql, params)
    return {'exams': [{**e, **compute_exam_ranks(e['exam_id'], student_id)} for e in exams]}


def _marks_card(student_id, exam_id):
    exam = query_one('SELECT * FROM exams WHERE id = $1', [exam_id])
    if not exam:
        raise HttpError(404, 'Exam not found.')
    sm = query("""SELECT sm.*, es.max_marks, es.passing_marks, es.exam_date, s.name as subject_name, s.code as subject_code,
           ep.file_url as evaluated_paper_url
        FROM student_marks sm JOIN exam_subjects es ON sm.exam_subject_id = es.id JOIN subjects s ON es.subject_id = s.id
        LEFT JOIN evaluated_papers ep ON ep.exam_subject_id = es.id AND ep.student_id = sm.student_id
        WHERE es.exam_id = $1 AND sm.student_id = $2 ORDER BY s.name ASC""", [exam_id, student_id])
    tmax = sum(float(m['max_marks']) for m in sm)
    tob = sum(float(m['marks_obtained']) for m in sm)
    r = compute_exam_ranks(exam_id, student_id)
    num = lambda x: int(x) if float(x).is_integer() else x  # noqa
    return {'exam': exam, 'subjectMarks': sm, 'totalMarks': num(tmax), 'totalObtained': num(tob),
            'percentage': round(tob / tmax * 100, 2) if tmax > 0 else 0,
            'sectionRank': r['section_rank'], 'overallRank': r['overall_rank']}


@router.get('/options/classes-batches', authenticate)
def options(req):
    b = req.query.get('branch_id') or req.user['branch_id']
    return {'classes': query('SELECT * FROM classes WHERE branch_id = $1 ORDER BY name ASC', [b]),
            'sections': query('SELECT sec.* FROM sections sec JOIN classes c ON sec.class_id = c.id WHERE c.branch_id = $1 ORDER BY sec.name ASC', [b]),
            'batches': query('SELECT * FROM batches WHERE branch_id = $1 ORDER BY name ASC', [b])}


@router.get('/', authenticate)
def list_students(req):
    q = req.query
    sql = """SELECT sp.id, sp.register_number, sp.name, sp.phone, sp.photo_url, sp.residence_status,
           sp.admission_type, sp.is_active, sp.class_id, sp.section_id, sp.batch_id,
           c.name as class_name, sec.name as section_name, b.name as batch_name,
           hr.room_number as hostel_room_number, hb.bed_number as hostel_bed_number,
           hbl.name as hostel_block_name, h.name as hostel_name
    FROM student_profiles sp JOIN classes c ON sp.class_id = c.id JOIN sections sec ON sp.section_id = sec.id
    JOIN batches b ON sp.batch_id = b.id LEFT JOIN hostel_beds hb ON hb.student_id = sp.id
    LEFT JOIN hostel_rooms hr ON hr.id = hb.room_id LEFT JOIN hostel_blocks hbl ON hbl.id = hr.block_id
    LEFT JOIN hostels h ON h.id = hbl.hostel_id WHERE sp.branch_id = $1"""
    params = [q.get('branch_id') or req.user['branch_id']]
    for key, col in (('class_id', 'class_id'), ('section_id', 'section_id'), ('batch_id', 'batch_id'),
                     ('admission_type', 'admission_type'), ('residence_status', 'residence_status')):
        if q.get(key):
            params.append(q[key]); sql += f' AND sp.{col} = ${len(params)}'
    if q.get('search'):
        like = f"%{q['search']}%"
        params += [like, like, like]
        n = len(params)
        sql += f' AND (sp.register_number ILIKE ${n-2} OR sp.phone ILIKE ${n-1} OR sp.name ILIKE ${n})'
    sql += ' ORDER BY sp.name ASC'
    rows = query(sql, params)
    return {'students': rows, 'total': len(rows)}


@router.get('/me/profile', authenticate)
def my_profile(req):
    sid = req.user.get('student_id')
    if not sid and req.user['role'] == 'PARENT':
        child = query_one('SELECT id FROM student_profiles WHERE parent_user_id = $1', [req.user['id']])
        sid = child['id'] if child else None
    if not sid:
        raise HttpError(404, 'No student profile is linked to this account.')
    p = query_one(PROFILE_SQL, [sid])
    if not p:
        raise HttpError(404, 'Student profile not found.')
    return {'profile': p}


@router.get('/:id', authenticate)
def get_student(req):
    id_ = req.params['id']
    if req.user['role'] == 'STUDENT' and req.user.get('student_id') != id_:
        raise HttpError(403, 'Access denied: you can only view your own profile.')
    p = query_one(PROFILE_SQL, [id_])
    if not p:
        raise HttpError(404, 'Student not found.')
    return {'profile': p, 'documents': query('SELECT * FROM student_documents WHERE student_id = $1', [id_])}


@router.post('/', authenticate, require_roles('ADMIN', 'PRINCIPAL', 'HOD'))
def create(req):
    b = req.body
    for k in ('name', 'register_number', 'parent_name', 'parent_phone', 'class_id', 'section_id', 'batch_id'):
        if not b.get(k):
            raise HttpError(400, 'name, register_number, parent_name, parent_phone, class_id, section_id and batch_id are required.')
    branch = b.get('branch_id') or req.user['branch_id']
    if query_one('SELECT id FROM student_profiles WHERE register_number = $1', [b['register_number']]):
        raise HttpError(409, 'A student with this register number already exists.')
    sid = uid('sp-')
    uname = b.get('username') or f"student_{b['register_number']}".lower()
    if query_one('SELECT id FROM users WHERE username = $1', [uname]):
        raise HttpError(409, 'Username already exists for this student.')
    user_id = uid('usr-student-')
    raw = str(b['password']) if b.get('password') and str(b['password']).strip() else secrets.token_hex(16)
    ph = bcrypt.hashpw(raw.encode(), bcrypt.gensalt(10)).decode()
    n = lambda k: b.get(k) or None  # noqa
    try:
        with transaction() as tx:
            tx.execute("""INSERT INTO users (id, branch_id, username, password_hash, role, name, email, phone, avatar_url, is_active)
                VALUES ($1,$2,$3,$4,'STUDENT',$5,$6,$7,$8,1)""", [user_id, branch, uname, ph, b['name'], n('email'), n('phone'), n('photo_url')])
            tx.execute("""INSERT INTO student_profiles (id, user_id, branch_id, register_number, name, photo_url, date_of_birth, gender, phone, email, address,
                parent_name, parent_phone, parent_email, class_id, section_id, batch_id, is_hostelite,
                category, sslc_result, residence_status, admission_type, is_active)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,1)""",
                       [sid, user_id, branch, b['register_number'], b['name'], n('photo_url'), n('date_of_birth'), n('gender'),
                        n('phone'), n('email'), n('address'), b['parent_name'], b['parent_phone'], n('parent_email'),
                        b['class_id'], b['section_id'], b['batch_id'], 1 if b.get('is_hostelite') else 0,
                        n('category'), n('sslc_result'), b.get('residence_status') or 'NON_RESIDENT', b.get('admission_type') or '1ST_PU'])
    except Exception as e:
        raise HttpError(500, 'Failed to create student: ' + str(e))
    log_audit(req, 'STUDENT_CREATED', 'student_profiles', sid, {'name': b['name'], 'register_number': b['register_number'],
              'class_id': b['class_id'], 'section_id': b['section_id'], 'batch_id': b['batch_id']})
    return {'success': True, 'id': sid, 'message': 'Student created successfully.'}, 201


@router.put('/:id', authenticate, require_roles('ADMIN', 'PRINCIPAL', 'HOD', 'TEACHER'))
def update(req):
    id_, b = req.params['id'], req.body
    s = query_one('SELECT id, user_id FROM student_profiles WHERE id = $1', [id_])
    if not s:
        raise HttpError(404, 'Student not found.')
    g = b.get
    hostel = None if 'is_hostelite' not in b or b['is_hostelite'] is None else (1 if b['is_hostelite'] else 0)
    execute("""UPDATE student_profiles SET name = COALESCE($1, name), date_of_birth = COALESCE($2, date_of_birth),
      gender = COALESCE($3, gender), phone = COALESCE($4, phone), email = COALESCE($5, email), address = COALESCE($6, address),
      parent_name = COALESCE($7, parent_name), parent_phone = COALESCE($8, parent_phone), parent_email = COALESCE($9, parent_email),
      class_id = COALESCE($10, class_id), section_id = COALESCE($11, section_id), batch_id = COALESCE($12, batch_id),
      is_hostelite = COALESCE($13, is_hostelite), category = COALESCE($14, category), sslc_result = COALESCE($15, sslc_result),
      residence_status = COALESCE($16, residence_status), admission_type = COALESCE($17, admission_type),
      photo_url = COALESCE($18, photo_url) WHERE id = $19""",
            [g('name'), g('date_of_birth'), g('gender'), g('phone'), g('email'), g('address'), g('parent_name'), g('parent_phone'),
             g('parent_email'), g('class_id'), g('section_id'), g('batch_id'), hostel, g('category'), g('sslc_result'),
             g('residence_status'), g('admission_type'), g('photo_url'), id_])
    if s['user_id'] and (g('name') or g('email') or g('phone') or g('photo_url')):
        execute("""UPDATE users SET name = COALESCE($1, name), email = COALESCE($2, email), phone = COALESCE($3, phone),
                   avatar_url = COALESCE($4, avatar_url) WHERE id = $5""",
                [g('name') or None, g('email') or None, g('phone') or None, g('photo_url') or None, s['user_id']])
    log_audit(req, 'STUDENT_UPDATED', 'student_profiles', id_, {'name': g('name'), 'class_id': g('class_id'), 'section_id': g('section_id')})
    return {'success': True, 'message': 'Student profile updated successfully.'}


@router.delete('/:id', authenticate, require_roles('ADMIN', 'PRINCIPAL'))
def deactivate(req):
    id_ = req.params['id']
    if not query_one('SELECT id FROM student_profiles WHERE id = $1', [id_]):
        raise HttpError(404, 'Student not found.')
    execute('UPDATE student_profiles SET is_active = 0 WHERE id = $1', [id_])
    log_audit(req, 'STUDENT_DEACTIVATED', 'student_profiles', id_, {})
    return {'success': True, 'message': 'Student deactivated successfully.'}


@router.post('/photo/upload', authenticate)
def upload_photo(req):
    f = req.files.get('photo')
    if not f:
        raise HttpError(400, 'Photo file is required.')
    name, url = save_upload(f[0], 'student_photos', 'student-')
    return {'success': True, 'fileUrl': url}


@router.get('/:id/documents', authenticate)
def docs(req):
    return {'documents': query('SELECT * FROM student_documents WHERE student_id = $1', [req.params['id']]), 'docTypes': DOC_TYPES}


@router.post('/:id/documents/upload', authenticate, require_roles('ADMIN', 'PRINCIPAL', 'HOD'))
def upload_doc(req):
    id_, b = req.params['id'], req.body
    f, doc_type = req.files.get('document'), b.get('doc_type')
    if not f or not doc_type:
        raise HttpError(400, 'document file and doc_type are required.')
    if doc_type not in DOC_TYPES:
        raise HttpError(400, f"doc_type must be one of: {', '.join(DOC_TYPES)}")
    if not query_one('SELECT id FROM student_profiles WHERE id = $1', [id_]):
        raise HttpError(404, 'Student not found.')
    _, url = save_upload(f[0], 'student_documents', 'doc-')
    doc_id = uid('sdoc-')
    execute("""INSERT INTO student_documents (id, student_id, doc_type, file_url, category, uploaded_by, uploaded_at)
        VALUES ($1,$2,$3,$4,$5,$6,CURRENT_TIMESTAMP) ON CONFLICT (student_id, doc_type) DO UPDATE SET
        file_url = excluded.file_url, category = excluded.category, uploaded_by = excluded.uploaded_by, uploaded_at = CURRENT_TIMESTAMP""",
            [doc_id, id_, doc_type, url, b.get('category') or None, req.user['id']])
    log_audit(req, 'STUDENT_DOCUMENT_UPLOADED', 'student_documents', doc_id, {'student_id': id_, 'doc_type': doc_type})
    return {'success': True, 'fileUrl': url, 'message': 'Document uploaded successfully.'}


@router.delete('/:id/documents/:docType', authenticate, require_roles('ADMIN', 'PRINCIPAL', 'HOD'))
def delete_doc(req):
    id_, dt = req.params['id'], req.params['docType']
    execute('DELETE FROM student_documents WHERE student_id = $1 AND doc_type = $2', [id_, dt])
    log_audit(req, 'STUDENT_DOCUMENT_DELETED', 'student_documents', id_, {'doc_type': dt})
    return {'success': True, 'message': 'Document removed.'}


def _ph():
    return ','.join(f'${i + 2}' for i in range(len(COMPETITIVE)))


@router.get('/:id/marks/theory', authenticate)
def theory(req):
    id_ = req.params['id']
    return _exam_list(f"""SELECT DISTINCT e.id as exam_id, e.name as exam_name, e.exam_type, e.start_date
        FROM exams e JOIN exam_subjects es ON es.exam_id = e.id JOIN student_marks sm ON sm.exam_subject_id = es.id
        WHERE sm.student_id = $1 AND e.exam_type NOT IN ({_ph()}) AND e.exam_type != 'Board Exam'
        ORDER BY e.start_date DESC""", [id_, *COMPETITIVE], id_)


@router.get('/:id/marks/theory/:examId', authenticate)
def theory_card(req):
    return _marks_card(req.params['id'], req.params['examId'])


@router.get('/:id/marks/competitive', authenticate)
def competitive(req):
    id_ = req.params['id']
    return _exam_list(f"""SELECT DISTINCT e.id as exam_id, e.name as exam_name, e.exam_type, e.start_date
        FROM exams e JOIN exam_subjects es ON es.exam_id = e.id JOIN student_marks sm ON sm.exam_subject_id = es.id
        WHERE sm.student_id = $1 AND e.exam_type IN ({_ph()}) ORDER BY e.start_date DESC""", [id_, *COMPETITIVE], id_)


@router.get('/:id/marks/competitive/:examId', authenticate)
def competitive_card(req):
    return _marks_card(req.params['id'], req.params['examId'])


@router.get('/:id/marks/board', authenticate)
def board(req):
    id_ = req.params['id']
    return _exam_list("""SELECT DISTINCT e.id as exam_id, e.name as exam_name, e.academic_year, e.exam_type, e.start_date
        FROM exams e JOIN exam_subjects es ON es.exam_id = e.id JOIN student_marks sm ON sm.exam_subject_id = es.id
        WHERE sm.student_id = $1 AND e.exam_type = 'Board Exam' ORDER BY e.start_date DESC""", [id_], id_)


@router.get('/:id/marks/board/:examId', authenticate)
def board_card(req):
    return _marks_card(req.params['id'], req.params['examId'])
