from core.http import Router, HttpError, uid
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit

router = Router()
ROLES = ('WARDEN', 'HEAD_WARDEN', 'ADMIN', 'PRINCIPAL', 'HOD')


@router.get('/', authenticate, require_roles(*ROLES))
def list_records(req):
    q = req.query
    params = [q.get('branch_id') or req.user['branch_id']]
    sql = """SELECT dr.*, sp.name as student_name, sp.register_number, u.name as reported_by_name
             FROM discipline_records dr JOIN student_profiles sp ON dr.student_id = sp.id
             LEFT JOIN users u ON dr.reported_by = u.id WHERE dr.branch_id = $1"""
    if q.get('student_id'):
        params.append(q['student_id']); sql += f' AND dr.student_id = ${len(params)}'
    sql += ' ORDER BY dr.incident_date DESC'
    return {'records': query(sql, params)}


@router.post('/', authenticate, require_roles(*ROLES))
def create(req):
    b = req.body
    if not b.get('student_id') or not b.get('incident_date') or not b.get('description'):
        raise HttpError(400, 'student_id, incident_date and description are required.')
    id_ = uid('disc-')
    execute("""INSERT INTO discipline_records (id, branch_id, student_id, incident_date, category, description, action_taken, reported_by)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8)""",
            [id_, b.get('branch_id') or req.user['branch_id'], b['student_id'], b['incident_date'],
             b.get('category') or None, b['description'], b.get('action_taken') or None, req.user['id']])
    log_audit(req, 'DISCIPLINE_RECORD_LOGGED', 'discipline_records', id_, {'student_id': b['student_id'], 'category': b.get('category')})
    return {'success': True, 'id': id_, 'message': 'Discipline record logged successfully.'}, 201


@router.put('/:id', authenticate, require_roles(*ROLES))
def update(req):
    id_, b = req.params['id'], req.body
    if not query_one('SELECT id FROM discipline_records WHERE id = $1', [id_]):
        raise HttpError(404, 'Discipline record not found.')
    execute('UPDATE discipline_records SET action_taken = COALESCE($1, action_taken), status = COALESCE($2, status) WHERE id = $3',
            [b.get('action_taken'), b.get('status'), id_])
    log_audit(req, 'DISCIPLINE_RECORD_UPDATED', 'discipline_records', id_, {'status': b.get('status')})
    return {'success': True, 'message': 'Discipline record updated successfully.'}
