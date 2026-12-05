import bcrypt
from core.http import Router, HttpError
from core.db import query_one
from core.auth import generate_token, authenticate
from core.audit import log_audit

router = Router()


@router.post('/login')
def login(req):
    b = req.body
    identifier = str(b.get('email') or b.get('username') or b.get('identifier') or '').strip()
    password = b.get('password')
    if not identifier or not password:
        raise HttpError(400, 'Email/Username and password are required.')
    user = query_one("""
      SELECT u.*, b.name as branch_name, b.code as branch_code,
             tp.id as teacher_profile_id, sp.id as student_profile_id
      FROM users u
      JOIN branches b ON u.branch_id = b.id
      LEFT JOIN teacher_profiles tp ON u.id = tp.user_id
      LEFT JOIN student_profiles sp ON u.id = sp.user_id
      WHERE u.username = $1
         OR LOWER(u.email) = LOWER($1)
         OR u.username = LOWER(SPLIT_PART($1, '@', 1))
         OR LOWER(u.role) = LOWER($1)
    """, [identifier])
    if not user:
        raise HttpError(401, 'User account not found.')
    try:
        ok = bcrypt.checkpw(str(password).encode(), user['password_hash'].encode())
    except ValueError:
        ok = False
    if not ok:
        raise HttpError(401, 'Invalid credentials. Please check your password.')
    if user['is_active'] != 1:
        raise HttpError(403, 'Account is deactivated. Please contact campus administration.')
    payload = {'id': user['id'], 'username': user['username'], 'role': user['role'], 'name': user['name'],
               'email': user['email'], 'phone': user['phone'], 'branch_id': user['branch_id'],
               'avatar_url': user['avatar_url'], 'teacher_id': user['teacher_profile_id'],
               'student_id': user['student_profile_id']}
    token = generate_token(payload)

    class _R:  # audit needs req.user
        user = payload
        ip = req.ip
    log_audit(_R, 'USER_LOGIN', 'users', user['id'],
              {'username': user['username'], 'email': user['email'], 'role': user['role']})
    return {'token': token, 'user': {**payload, 'branch_name': user['branch_name'], 'branch_code': user['branch_code']}}


@router.get('/me', authenticate)
def me(req):
    u = query_one("""
      SELECT u.*, b.name as branch_name, b.code as branch_code, b.city as branch_city,
             tp.id as teacher_profile_id, sp.id as student_profile_id
      FROM users u JOIN branches b ON u.branch_id = b.id
      LEFT JOIN teacher_profiles tp ON u.id = tp.user_id
      LEFT JOIN student_profiles sp ON u.id = sp.user_id
      WHERE u.id = $1""", [req.user['id']])
    if not u:
        raise HttpError(404, 'User not found.')
    return {'user': {'id': u['id'], 'username': u['username'], 'role': u['role'], 'name': u['name'],
                     'email': u['email'], 'phone': u['phone'], 'branch_id': u['branch_id'],
                     'branch_name': u['branch_name'], 'branch_code': u['branch_code'],
                     'branch_city': u['branch_city'], 'avatar_url': u['avatar_url'],
                     'staff_category': u['staff_category'], 'teacher_id': u['teacher_profile_id'],
                     'student_id': u['student_profile_id']}}
