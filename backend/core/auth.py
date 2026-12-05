"""JWT auth, byte-compatible with middleware/auth.ts (HS256, same secret, same claims, 7d)."""
import datetime as dt
import jwt
from django.conf import settings
from .db import query_one
from .http import HttpError

ROLES = ['ADMIN', 'PRINCIPAL', 'HOD', 'TEACHER', 'FLOOR_ATTENDER', 'NON_TEACHING_STAFF', 'GATE_STAFF',
         'WARDEN', 'HEAD_WARDEN', 'STUDENT', 'PARENT', 'EXAM_DEPARTMENT']


def generate_token(user: dict) -> str:
    now = dt.datetime.now(dt.timezone.utc)
    payload = {k: v for k, v in user.items() if v is not None}
    payload.update(iat=now, exp=now + dt.timedelta(days=7))
    return jwt.encode(payload, settings.JWT_SECRET, algorithm='HS256')


def authenticate(req):
    h = req.headers.get('authorization', '')
    if not h.startswith('Bearer '):
        raise HttpError(401, 'Unauthorized. No token provided.')
    token = h.split(' ')[1] if len(h.split(' ')) > 1 else ''
    try:
        decoded = jwt.decode(token, settings.JWT_SECRET, algorithms=['HS256'])
    except Exception:
        raise HttpError(401, 'Invalid or expired token.')
    row = query_one('SELECT is_active FROM users WHERE id = $1', [decoded.get('id')])
    if not row or row['is_active'] != 1:
        raise HttpError(401, 'User account is inactive or not found.')
    req.user = decoded


def require_roles(*roles):
    def mw(req):
        if not req.user:
            raise HttpError(401, 'Unauthorized.')
        if req.user.get('role') not in roles and req.user.get('role') != 'ADMIN':
            raise HttpError(403, f"Forbidden: Access requires one of [{', '.join(roles)}] role.")
    return mw
