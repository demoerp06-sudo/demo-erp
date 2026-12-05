from core.db import query_one


def resolve_hod_department_id(req):
    """The calling HOD's own department id (or None). Never trust a client-supplied department."""
    if req.user['role'] != 'HOD':
        return None
    d = query_one('SELECT id FROM departments WHERE hod_user_id = $1', [req.user['id']])
    return d['id'] if d else None
