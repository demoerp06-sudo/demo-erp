import re
import secrets
import bcrypt
from core.http import Router, HttpError, uid
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit

router = Router()
STAFF_CATEGORIES = ['Floor In Charge', 'Cleaning', 'Bus', 'Warden', 'Mess']
CATEGORY_TO_ROLE = {'Floor In Charge': 'FLOOR_ATTENDER', 'Warden': 'WARDEN', 'Cleaning': 'NON_TEACHING_STAFF',
                    'Bus': 'NON_TEACHING_STAFF', 'Mess': 'NON_TEACHING_STAFF'}
NON_TEACHING = ['NON_TEACHING_STAFF', 'FLOOR_ATTENDER', 'WARDEN', 'HEAD_WARDEN', 'GATE_STAFF']


@router.get('/categories', authenticate)
def categories(req):
    return {'categories': STAFF_CATEGORIES}


@router.get('/', authenticate)
def list_staff(req):
    q = req.query
    sql = """SELECT u.id, u.branch_id, u.role, u.staff_category, u.username, u.email, u.name, u.phone, u.avatar_url, u.is_active, u.created_at,
           b.name as branch_name, b.code as branch_code, b.city as branch_city,
           COALESCE((SELECT sat.status FROM staff_attendance sat WHERE sat.user_id = u.id AND sat.date = TO_CHAR(CURRENT_DATE, 'YYYY-MM-DD')), 'PRESENT') as attendance_status
        FROM users u JOIN branches b ON u.branch_id = b.id WHERE u.branch_id = $1 AND u.role = ANY($2)"""
    params = [q.get('branch_id') or req.user['branch_id'], [q['role']] if q.get('role') else NON_TEACHING]
    if q.get('category'):
        params.append(q['category']); sql += f' AND u.staff_category = ${len(params)}'
    if q.get('search'):
        params.append(f"%{q['search'].lower()}%"); n = len(params)
        sql += f' AND (LOWER(u.name) LIKE ${n} OR LOWER(u.username) LIKE ${n} OR LOWER(u.email) LIKE ${n} OR u.phone LIKE ${n})'
    sql += ' ORDER BY u.role, u.name ASC'
    return {'staffMembers': query(sql, params)}


@router.get('/:id', authenticate)
def get_staff(req):
    s = query_one("""SELECT u.id, u.branch_id, u.role, u.username, u.email, u.name, u.phone, u.avatar_url, u.is_active, u.created_at,
           b.name as branch_name, b.code as branch_code, b.city as branch_city
        FROM users u JOIN branches b ON u.branch_id = b.id WHERE u.id = $1""", [req.params['id']])
    if not s:
        raise HttpError(404, 'Staff member not found.')
    return {'staff': s}


@router.post('/', authenticate, require_roles('ADMIN', 'PRINCIPAL'))
def create(req):
    b = req.body
    name, cat, role = b.get('name'), b.get('staff_category'), b.get('role')
    if not name or (not role and not cat):
        raise HttpError(400, 'Name and a role/department are required.')
    if cat and cat not in STAFF_CATEGORIES:
        raise HttpError(400, f"Invalid department. Allowed: {', '.join(STAFF_CATEGORIES)}")
    if not role and cat:
        role = CATEGORY_TO_ROLE.get(cat)
    if role not in NON_TEACHING:
        raise HttpError(400, f"Invalid non-teaching role. Allowed: {', '.join(NON_TEACHING)}")
    uid_ = uid('usr-')
    email = b.get('email')
    username = b.get('username') or (email.split('@')[0] if email else None) or re.sub(r'\s+', '.', name.lower())
    raw = str(b['password']) if b.get('password') and str(b['password']).strip() else secrets.token_hex(16)
    ph = bcrypt.hashpw(raw.encode(), bcrypt.gensalt(10)).decode()
    execute("""INSERT INTO users (id, branch_id, role, staff_category, username, email, password_hash, name, phone, is_active)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,1)""",
            [uid_, req.user['branch_id'], role, cat or None, username, email or None, ph, name, b.get('phone') or ''])
    log_audit(req, 'STAFF_REGISTERED', 'users', uid_, {'name': name, 'role': role, 'staff_category': cat, 'email': email or None})
    return {'success': True, 'message': f"{cat or role.replace('_', ' ', 1)} staff account created successfully.", 'staffId': uid_}, 201


@router.put('/:id', authenticate, require_roles('ADMIN', 'PRINCIPAL'))
def update(req):
    b = req.body
    if b.get('staff_category') and b['staff_category'] not in STAFF_CATEGORIES:
        raise HttpError(400, f"Invalid department. Allowed: {', '.join(STAFF_CATEGORIES)}")
    execute("""UPDATE users SET name = COALESCE($1, name), phone = COALESCE($2, phone), role = COALESCE($3, role),
               staff_category = COALESCE($4, staff_category), is_active = COALESCE($5, is_active), updated_at = CURRENT_TIMESTAMP
               WHERE id = $6""",
            [b.get('name'), b.get('phone'), b.get('role'), b.get('staff_category'), b.get('is_active'), req.params['id']])
    log_audit(req, 'STAFF_UPDATED', 'users', req.params['id'], {'name': b.get('name'), 'role': b.get('role'), 'staff_category': b.get('staff_category')})
    return {'success': True, 'message': 'Staff profile updated successfully.'}


@router.post('/:id/attendance', authenticate, require_roles('ADMIN', 'PRINCIPAL', 'HOD'))
def attendance(req):
    b = req.body
    if b.get('status') not in ('PRESENT', 'ABSENT'):
        raise HttpError(400, 'status must be PRESENT or ABSENT.')
    import datetime as dt
    date = b.get('date') or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d')
    execute("""INSERT INTO staff_attendance (id, user_id, date, status, marked_by) VALUES ($1,$2,$3,$4,$5)
        ON CONFLICT (user_id, date) DO UPDATE SET status = EXCLUDED.status, marked_by = EXCLUDED.marked_by, updated_at = CURRENT_TIMESTAMP""",
            [uid('satt-'), req.params['id'], date, b['status'], req.user['id']])
    log_audit(req, 'STAFF_ATTENDANCE_MARKED', 'staff_attendance', req.params['id'], {'status': b['status'], 'date': date})
    return {'success': True, 'message': f"Marked {b['status'].lower()} for {date}."}
