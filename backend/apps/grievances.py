from core.http import Router, HttpError, uid
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit

router = Router()
STAFF = ('WARDEN', 'HEAD_WARDEN', 'ADMIN', 'PRINCIPAL')


@router.post('/', authenticate)
def file_grievance(req):
    student_id = req.user.get('student_id')
    b = req.body
    if not student_id:
        raise HttpError(403, 'Only a student account can file a grievance.')
    if not b.get('subject') or not b.get('description'):
        raise HttpError(400, 'subject and description are required.')
    s = query_one('SELECT branch_id, residence_status FROM student_profiles WHERE id = ?', [student_id])
    if not s:
        raise HttpError(404, 'Student profile not found.')
    if s['residence_status'] != 'RESIDENT':
        raise HttpError(403, 'Grievances are available to hostel residents only.')
    id_ = uid('grv-')
    execute("""INSERT INTO grievances (id, branch_id, student_id, category, subject, description, status)
               VALUES (?, ?, ?, ?, ?, ?, 'OPEN')""",
            [id_, s['branch_id'], student_id, b.get('category') or 'GENERAL', b['subject'], b['description']])
    log_audit(req, 'GRIEVANCE_FILED', 'grievances', id_, {'category': b.get('category'), 'subject': b['subject']})
    return {'success': True, 'id': id_, 'message': 'Grievance submitted to the Warden.'}, 201


@router.get('/mine', authenticate)
def mine(req):
    sid = req.query.get('student_id') or req.user.get('student_id')
    if not sid:
        raise HttpError(400, 'No student profile linked to this account.')
    if req.user['role'] == 'STUDENT' and req.user.get('student_id') != sid:
        raise HttpError(403, 'Access denied: you can only view your own grievances.')
    return {'grievances': query("""SELECT g.*, u.name as responded_by_name FROM grievances g
        LEFT JOIN users u ON g.responded_by = u.id WHERE g.student_id = ? ORDER BY g.created_at DESC""", [sid])}


@router.get('/', authenticate, require_roles(*STAFF))
def queue(req):
    sql = """SELECT g.*, sp.name as student_name, sp.register_number, u.name as responded_by_name
             FROM grievances g JOIN student_profiles sp ON g.student_id = sp.id
             LEFT JOIN users u ON g.responded_by = u.id WHERE g.branch_id = ?"""
    params = [req.query.get('branch_id') or req.user['branch_id']]
    if req.query.get('status'):
        sql += ' AND g.status = ?'; params.append(req.query['status'])
    sql += ' ORDER BY g.created_at DESC'
    return {'grievances': query(sql, params)}


@router.put('/:id/respond', authenticate, require_roles(*STAFF))
def respond(req):
    b = req.body
    if b.get('status') and b['status'] not in ('OPEN', 'IN_PROGRESS', 'RESOLVED'):
        raise HttpError(400, 'status must be OPEN, IN_PROGRESS or RESOLVED.')
    execute("""UPDATE grievances SET status = COALESCE(?, status), response = COALESCE(?, response),
               responded_by = ?, responded_at = CURRENT_TIMESTAMP WHERE id = ?""",
            [b.get('status') or None, b.get('response') or None, req.user['id'], req.params['id']])
    log_audit(req, 'GRIEVANCE_RESPONDED', 'grievances', req.params['id'], {'status': b.get('status'), 'hasResponse': bool(b.get('response'))})
    return {'success': True, 'message': 'Grievance updated.'}
