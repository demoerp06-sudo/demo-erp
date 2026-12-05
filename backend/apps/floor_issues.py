from core.http import Router, HttpError, uid, js_num
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit

router = Router()
REPORTER = ('FLOOR_ATTENDER', 'TEACHER', 'HOD', 'ADMIN', 'PRINCIPAL')
RESOLVER = ('ADMIN', 'PRINCIPAL', 'HOD')


@router.get('/', authenticate, require_roles(*REPORTER))
def list_issues(req):
    q = req.query
    params = [q.get('branch_id') or req.user['branch_id']]
    sql = """SELECT fi.*, r.room_number, u.name as reported_by_name FROM floor_issues fi
             LEFT JOIN rooms r ON fi.room_id = r.id LEFT JOIN users u ON fi.reported_by = u.id WHERE fi.branch_id = $1"""
    if q.get('status'):
        params.append(q['status']); sql += f' AND fi.status = ${len(params)}'
    if q.get('floor'):
        params.append(js_num(q['floor'])); sql += f' AND fi.floor = ${len(params)}'
    sql += ' ORDER BY fi.created_at DESC'
    return {'issues': query(sql, params)}


@router.post('/', authenticate, require_roles(*REPORTER))
def create(req):
    b = req.body
    if not b.get('description'):
        raise HttpError(400, 'description is required.')
    id_ = uid('issue-')
    execute("""INSERT INTO floor_issues (id, branch_id, floor, room_id, category, description, reported_by)
               VALUES ($1,$2,$3,$4,$5,$6,$7)""",
            [id_, b.get('branch_id') or req.user['branch_id'], b.get('floor') or None, b.get('room_id') or None,
             b.get('category') or 'MAINTENANCE', b['description'], req.user['id']])
    log_audit(req, 'FLOOR_ISSUE_REPORTED', 'floor_issues', id_, {'floor': b.get('floor'), 'category': b.get('category')})
    return {'success': True, 'id': id_, 'message': 'Issue reported successfully.'}, 201


@router.put('/:id', authenticate, require_roles(*RESOLVER))
def update(req):
    id_, status = req.params['id'], req.body.get('status')
    if not query_one('SELECT id FROM floor_issues WHERE id = $1', [id_]):
        raise HttpError(404, 'Issue not found.')
    execute("""UPDATE floor_issues SET status = COALESCE($1, status),
               resolved_at = CASE WHEN $1 = 'RESOLVED' THEN CURRENT_TIMESTAMP ELSE resolved_at END WHERE id = $2""", [status, id_])
    log_audit(req, 'FLOOR_ISSUE_UPDATED', 'floor_issues', id_, {'status': status})
    return {'success': True, 'message': 'Issue updated successfully.'}
