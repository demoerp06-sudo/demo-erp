import datetime as dt
import logging
import secrets
import bcrypt
from core.http import Router, HttpError, uid, today_str
from core.db import query, query_one, execute, transaction
from core.auth import authenticate, require_roles
from core.audit import log_audit
from utils.hod_scope import resolve_hod_department_id

router = Router()
log = logging.getLogger(__name__)
TEACHER_DESIGNATIONS = ['Professor & HOD', 'Senior Faculty', 'Faculty', 'Lab Faculty']
REQUIRED_DEPARTMENTS = [('Physics Department', 'PHY'), ('Chemistry Department', 'CHEM'), ('Mathematics Department', 'MATH'),
                        ('Biology Department', 'BIO'), ('Computer Science Department', 'CS'), ('Electronics Department', 'ELEC'),
                        ('Kannada Department', 'KAN'), ('Sanskrit Department', 'SANS'), ('Hindi Department', 'HIN'),
                        ('English Department', 'ENG')]
DAY_ORDER = """CASE tt.day_of_week WHEN 'Monday' THEN 1 WHEN 'Tuesday' THEN 2 WHEN 'Wednesday' THEN 3
        WHEN 'Thursday' THEN 4 WHEN 'Friday' THEN 5 WHEN 'Saturday' THEN 6 ELSE 7 END"""
ASSIGN_SQL = """SELECT ta.*, d.name as department_name, s.name as subject_name, s.code as subject_code,
       c.name as class_name, sec.name as section_name, b.name as batch_name
    FROM teacher_assignments ta JOIN departments d ON ta.department_id = d.id JOIN subjects s ON ta.subject_id = s.id
    JOIN classes c ON ta.class_id = c.id JOIN sections sec ON ta.section_id = sec.id JOIN batches b ON ta.batch_id = b.id
    WHERE ta.teacher_id = $1"""


def _ensure_departments(branch):
    for name, code in REQUIRED_DEPARTMENTS:
        execute("""INSERT INTO departments (id, branch_id, name, code) SELECT $1::varchar, $2::varchar, $3::varchar, $4::varchar
                   WHERE NOT EXISTS (SELECT 1 FROM departments WHERE branch_id = $2 AND code = $4)""",
                [f'dept-{code.lower()}-{branch}', branch, name, code])


@router.get('/departments', authenticate)
def departments(req):
    branch = req.query.get('branch_id') or req.user['branch_id']
    try:
        _ensure_departments(branch)
    except Exception as e:
        log.error('ensureRequiredDepartments failed: %s', e)
    hod = resolve_hod_department_id(req)
    if hod:
        return {'departments': query('SELECT * FROM departments WHERE id = $1', [hod])}
    return {'departments': query('SELECT * FROM departments WHERE branch_id = $1 OR branch_id IS NULL ORDER BY name ASC', [branch])}


@router.get('/designations', authenticate)
def designations(req):
    return {'designations': TEACHER_DESIGNATIONS}


@router.get('/metadata/options', authenticate)
def options(req):
    b = req.query.get('branch_id') or req.user['branch_id']
    return {'departments': query('SELECT * FROM departments WHERE branch_id = $1 OR branch_id IS NULL ORDER BY name ASC', [b]),
            'classes': query('SELECT * FROM classes WHERE branch_id = $1 ORDER BY name ASC', [b]),
            'sections': query('SELECT * FROM sections ORDER BY name ASC'),
            'batches': query('SELECT * FROM batches ORDER BY name ASC'),
            'subjects': query('SELECT * FROM subjects ORDER BY name ASC')}


@router.get('/me/profile', authenticate)
def me_profile(req):
    p = query_one("""SELECT tp.*, u.name, u.email as user_email, u.phone as user_phone, u.avatar_url,
           d.name as department_name, d.code as department_code, b.name as branch_name, b.code as branch_code, b.city as branch_city
        FROM teacher_profiles tp JOIN users u ON tp.user_id = u.id JOIN branches b ON u.branch_id = b.id
        LEFT JOIN departments d ON tp.department_id = d.id WHERE tp.user_id = $1 OR tp.id = $2""",
                  [req.user['id'], req.user.get('teacher_id') or ''])
    if not p:
        raise HttpError(404, 'Teacher profile not found.')
    return {'profile': p, 'assignments': query(ASSIGN_SQL, [p['id']])}


@router.get('/me/timetable', authenticate)
def me_timetable(req):
    tid = req.user.get('teacher_id')
    if not tid and req.user['role'] not in ('ADMIN', 'HOD', 'PRINCIPAL'):
        raise HttpError(400, 'No teacher profile linked to this account.')
    target = req.query.get('teacher_id') or tid
    names = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
    now = dt.datetime.now(dt.timezone.utc)
    day = names[(now.weekday() + 1) % 7]
    cur = 'Monday' if day == 'Sunday' else day
    today = today_str()
    weekly = query(f"""SELECT tt.*, s.name as subject_name, s.code as subject_code, c.name as class_name, sec.name as section_name,
           b.name as batch_name, r.room_number, r.floor, tp.employee_id, u.name as teacher_name
        FROM timetable_entries tt JOIN subjects s ON tt.subject_id = s.id JOIN classes c ON tt.class_id = c.id
        JOIN sections sec ON tt.section_id = sec.id JOIN batches b ON tt.batch_id = b.id JOIN rooms r ON tt.room_id = r.id
        JOIN teacher_profiles tp ON tt.teacher_id = tp.id JOIN users u ON tp.user_id = u.id
        WHERE tt.teacher_id = $1 ORDER BY {DAY_ORDER}, tt.period_number ASC""", [target])
    subs = query("""SELECT sa.*, tt.period_number, tt.start_time, tt.end_time, s.name as subject_name, c.name as class_name,
           sec.name as section_name, b.name as batch_name, r.room_number, r.floor, orig_u.name as original_teacher_name,
           assigner.name as assigned_by_name
        FROM substitution_assignments sa JOIN timetable_entries tt ON sa.timetable_entry_id = tt.id
        JOIN subjects s ON tt.subject_id = s.id JOIN classes c ON tt.class_id = c.id JOIN sections sec ON tt.section_id = sec.id
        JOIN batches b ON tt.batch_id = b.id JOIN rooms r ON tt.room_id = r.id
        JOIN teacher_profiles orig_tp ON sa.original_teacher_id = orig_tp.id JOIN users orig_u ON orig_tp.user_id = orig_u.id
        JOIN users assigner ON sa.assigned_by = assigner.id WHERE sa.substitute_teacher_id = $1 AND sa.date = $2""", [target, today])
    pending = query("""SELECT ls.*, s.name as subject_name, c.name as class_name, sec.name as section_name, r.room_number
        FROM lecture_sessions ls JOIN subjects s ON ls.subject_id = s.id JOIN classes c ON ls.class_id = c.id
        JOIN sections sec ON ls.section_id = sec.id JOIN rooms r ON ls.room_id = r.id
        WHERE (ls.teacher_id = $1 OR ls.substitute_teacher_id = $2) AND ls.date = $3 AND ls.finalization_status = 'PENDING'""",
                    [target, target, today])
    tests = query("""SELECT es.*, e.name as exam_name, e.exam_type, e.start_date, s.name as subject_name, c.name as class_name
        FROM exam_subjects es JOIN exams e ON es.exam_id = e.id JOIN subjects s ON es.subject_id = s.id
        JOIN classes c ON es.class_id = c.id ORDER BY e.start_date ASC LIMIT 5""")
    return {'currentDay': cur, 'todayDate': today, 'todayTimetable': [t for t in weekly if t['day_of_week'] == cur],
            'weeklyTimetable': weekly, 'substitutionDuties': subs, 'pendingAttendanceLectures': pending, 'upcomingTests': tests}


@router.post('/substitutions/:id/acknowledge', authenticate, require_roles('TEACHER', 'HOD', 'ADMIN', 'PRINCIPAL'))
def acknowledge(req):
    id_ = req.params['id']
    duty = query_one('SELECT * FROM substitution_assignments WHERE id = $1', [id_])
    if not duty:
        raise HttpError(404, 'Substitution duty record not found.')
    execute("UPDATE substitution_assignments SET status = 'ACKNOWLEDGED', acknowledged_at = CURRENT_TIMESTAMP WHERE id = $1", [id_])
    log_audit(req, 'SUBSTITUTION_ACKNOWLEDGED', 'substitution_assignments', id_, {'dutyId': id_, 'substituteId': duty['substitute_teacher_id']})
    return {'success': True, 'message': 'Substitution duty acknowledged successfully.'}


@router.get('/', authenticate)
def list_teachers(req):
    q = req.query
    dept = resolve_hod_department_id(req) or q.get('department_id')
    sql = """SELECT tp.*, u.name, u.username, u.email, u.phone, u.avatar_url, u.is_active, d.name as department_name, d.code as department_code,
           b.name as branch_name,
           (SELECT COUNT(*) FROM teacher_assignments ta WHERE ta.teacher_id = tp.id) as assignment_count,
           (SELECT COUNT(*) FROM timetable_entries tt WHERE tt.teacher_id = tp.id) as period_count,
           EXISTS(SELECT 1 FROM teacher_absences ab WHERE ab.teacher_id = tp.id AND ab.status = 'RECORDED' AND ab.date = TO_CHAR(CURRENT_DATE, 'YYYY-MM-DD')) as is_absent_today
        FROM teacher_profiles tp JOIN users u ON tp.user_id = u.id JOIN branches b ON u.branch_id = b.id
        LEFT JOIN departments d ON tp.department_id = d.id WHERE u.branch_id = $1"""
    params = [q.get('branch_id') or req.user['branch_id']]
    if dept:
        params.append(dept); sql += f' AND tp.department_id = ${len(params)}'
    if q.get('search'):
        params.append(f"%{q['search'].lower()}%"); n = len(params)
        sql += f' AND (LOWER(u.name) LIKE ${n} OR LOWER(tp.employee_id) LIKE ${n} OR LOWER(tp.qualification) LIKE ${n})'
    sql += ' ORDER BY u.name ASC'
    return {'teachers': query(sql, params)}


@router.get('/:id', authenticate)
def get_teacher(req):
    id_ = req.params['id']
    p = query_one("""SELECT tp.*, u.name, u.email as user_email, u.phone as user_phone, u.avatar_url, u.is_active,
           d.name as department_name, d.code as department_code, b.name as branch_name, b.code as branch_code, b.city as branch_city
        FROM teacher_profiles tp JOIN users u ON tp.user_id = u.id JOIN branches b ON u.branch_id = b.id
        LEFT JOIN departments d ON tp.department_id = d.id WHERE tp.id = $1""", [id_])
    if not p:
        raise HttpError(404, 'Teacher not found.')
    tt = query(f"""SELECT tt.*, s.name as subject_name, s.code as subject_code, c.name as class_name, sec.name as section_name,
           b.name as batch_name, r.room_number, r.floor, sa.status as substitution_status, sa.date as substitution_date,
           sub_u.name as substitute_teacher_name, sub_tp.employee_id as substitute_employee_id
        FROM timetable_entries tt JOIN subjects s ON tt.subject_id = s.id JOIN classes c ON tt.class_id = c.id
        JOIN sections sec ON tt.section_id = sec.id JOIN batches b ON tt.batch_id = b.id JOIN rooms r ON tt.room_id = r.id
        LEFT JOIN substitution_assignments sa ON sa.timetable_entry_id = tt.id AND sa.date = $2
        LEFT JOIN teacher_profiles sub_tp ON sa.substitute_teacher_id = sub_tp.id LEFT JOIN users sub_u ON sub_tp.user_id = sub_u.id
        WHERE tt.teacher_id = $1 ORDER BY {DAY_ORDER}, tt.period_number ASC""", [id_, today_str()])
    return {'profile': p, 'assignments': query(ASSIGN_SQL, [id_]), 'timetable': tt}


@router.post('/', authenticate, require_roles('ADMIN', 'PRINCIPAL', 'HOD'))
def create(req):
    b = req.body
    if not b.get('name') or not b.get('employee_id') or not b.get('department_id'):
        raise HttpError(400, 'Name, employee ID, and department are required.')
    if b.get('designation') and b['designation'] not in TEACHER_DESIGNATIONS:
        raise HttpError(400, f"Invalid designation. Allowed: {', '.join(TEACHER_DESIGNATIONS)}")
    user_id, tid = uid('usr-'), uid('tchr-')
    email = b.get('email')
    username = email.split('@')[0] if email else b['employee_id'].lower()
    raw = str(b['password']) if b.get('password') and str(b['password']).strip() else secrets.token_hex(16)
    ph = bcrypt.hashpw(raw.encode(), bcrypt.gensalt(10)).decode()
    try:
        exp = int(float(b.get('experience_years') or 0))
    except (TypeError, ValueError):
        exp = 0
    with transaction() as tx:
        tx.execute("""INSERT INTO users (id, branch_id, role, username, email, password_hash, name, phone, is_active)
                      VALUES ($1,$2,'TEACHER',$3,$4,$5,$6,$7,1)""",
                   [user_id, req.user['branch_id'], username, email or None, ph, b['name'], b.get('phone') or ''])
        tx.execute("""INSERT INTO teacher_profiles (id, user_id, department_id, employee_id, designation, qualification, specialization, experience_years)
                      VALUES ($1,$2,$3,$4,$5,$6,$7,$8)""",
                   [tid, user_id, b['department_id'], b['employee_id'], b.get('designation') or 'Faculty',
                    b.get('qualification') or '', b.get('specialization') or '', exp])
    log_audit(req, 'TEACHER_CREATED', 'teacher_profiles', tid, {'name': b['name'], 'employee_id': b['employee_id'], 'department_id': b['department_id']})
    return {'success': True, 'message': 'Teacher profile and account created successfully.', 'teacherId': tid, 'userId': user_id}, 201


@router.put('/:id', authenticate, require_roles('ADMIN', 'PRINCIPAL', 'HOD'))
def update(req):
    id_, b = req.params['id'], req.body
    if b.get('designation') and b['designation'] not in TEACHER_DESIGNATIONS:
        raise HttpError(400, f"Invalid designation. Allowed: {', '.join(TEACHER_DESIGNATIONS)}")
    t = query_one('SELECT user_id FROM teacher_profiles WHERE id = $1', [id_])
    if not t:
        raise HttpError(404, 'Teacher profile not found.')
    with transaction() as tx:
        if b.get('name') or 'phone' in b or 'is_active' in b:
            tx.execute("""UPDATE users SET name = COALESCE($1, name), phone = COALESCE($2, phone), is_active = COALESCE($3, is_active),
                          updated_at = CURRENT_TIMESTAMP WHERE id = $4""", [b.get('name'), b.get('phone'), b.get('is_active'), t['user_id']])
        tx.execute("""UPDATE teacher_profiles SET department_id = COALESCE($1, department_id), employee_id = COALESCE($2, employee_id),
            designation = COALESCE($3, designation), qualification = COALESCE($4, qualification),
            specialization = COALESCE($5, specialization), experience_years = COALESCE($6, experience_years) WHERE id = $7""",
                   [b.get('department_id'), b.get('employee_id'), b.get('designation'), b.get('qualification'),
                    b.get('specialization'), b.get('experience_years'), id_])
    log_audit(req, 'TEACHER_UPDATED', 'teacher_profiles', id_, {'designation': b.get('designation'), 'qualification': b.get('qualification')})
    return {'success': True, 'message': 'Teacher profile updated successfully.'}


@router.post('/:id/assign', authenticate, require_roles('ADMIN', 'PRINCIPAL', 'HOD'))
def assign(req):
    id_, b = req.params['id'], req.body
    if not all(b.get(k) for k in ('subject_id', 'class_id', 'section_id', 'batch_id')):
        raise HttpError(400, 'Subject, class, section, and batch are required.')
    asg = uid('asg-')
    dept = b.get('department_id')
    if not dept:
        r = query_one('SELECT department_id FROM teacher_profiles WHERE id = $1', [id_])
        dept = r['department_id'] if r else None
    execute("""INSERT INTO teacher_assignments (id, teacher_id, department_id, subject_id, class_id, section_id, batch_id, academic_year_id, is_class_teacher)
               VALUES ($1,$2,$3,$4,$5,$6,$7,'ay-2026-27',$8)""",
            [asg, id_, dept, b['subject_id'], b['class_id'], b['section_id'], b['batch_id'], 1 if b.get('is_class_teacher') else 0])
    log_audit(req, 'TEACHER_ASSIGNED', 'teacher_assignments', asg, {'teacherId': id_, 'subject_id': b['subject_id'], 'class_id': b['class_id']})
    return {'success': True, 'message': 'Academic assignment saved successfully.', 'assignmentId': asg}, 201
