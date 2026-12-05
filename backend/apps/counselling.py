from core.http import Router, HttpError, uid
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit

router = Router()
ROLES = ('TEACHER', 'HOD', 'ADMIN', 'PRINCIPAL')


@router.get('/', authenticate, require_roles(*ROLES))
def list_records(req):
    q = req.query
    params = [q.get('branch_id') or req.user['branch_id']]
    sql = """SELECT cr.*, sp.name as student_name, sp.register_number, u.name as counsellor_name
             FROM counselling_records cr JOIN student_profiles sp ON cr.student_id = sp.id
             JOIN users u ON cr.counsellor_id = u.id WHERE cr.branch_id = $1"""
    if q.get('student_id'):
        params.append(q['student_id']); sql += f' AND cr.student_id = ${len(params)}'
    if q.get('mine') == 'true':
        params.append(req.user['id']); sql += f' AND cr.counsellor_id = ${len(params)}'
    sql += ' ORDER BY cr.session_date DESC'
    return {'records': query(sql, params)}


@router.post('/', authenticate, require_roles(*ROLES))
def create(req):
    b = req.body
    if not b.get('student_id') or not b.get('session_date'):
        raise HttpError(400, 'student_id and session_date are required.')
    id_ = uid('couns-')
    execute("""INSERT INTO counselling_records (id, branch_id, student_id, counsellor_id, session_date, reason, notes, follow_up_date)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8)""",
            [id_, b.get('branch_id') or req.user['branch_id'], b['student_id'], req.user['id'], b['session_date'],
             b.get('reason') or None, b.get('notes') or None, b.get('follow_up_date') or None])
    log_audit(req, 'COUNSELLING_LOGGED', 'counselling_records', id_, {'student_id': b['student_id'], 'session_date': b['session_date']})
    return {'success': True, 'id': id_, 'message': 'Counselling session logged successfully.'}, 201


@router.put('/:id', authenticate, require_roles(*ROLES))
def update(req):
    id_, b = req.params['id'], req.body
    rec = query_one('SELECT counsellor_id FROM counselling_records WHERE id = $1', [id_])
    if not rec:
        raise HttpError(404, 'Counselling record not found.')
    if rec['counsellor_id'] != req.user['id'] and req.user['role'] not in ('ADMIN', 'PRINCIPAL', 'HOD'):
        raise HttpError(403, 'You can only update your own counselling records.')
    execute("""UPDATE counselling_records SET notes = COALESCE($1, notes), follow_up_date = $2,
               status = COALESCE($3, status), updated_at = CURRENT_TIMESTAMP WHERE id = $4""",
            [b.get('notes'), b.get('follow_up_date') or None, b.get('status'), id_])
    log_audit(req, 'COUNSELLING_UPDATED', 'counselling_records', id_, {'status': b.get('status')})
    return {'success': True, 'message': 'Counselling record updated successfully.'}
