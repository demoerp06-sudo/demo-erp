from core.http import Router, HttpError, uid
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit

router = Router()
BATCH_PRESETS = [{'name': 'NEET Batch', 'code': 'NEET'}, {'name': 'JEE Batch', 'code': 'JEE'},
                 {'name': 'KCET Batch', 'code': 'KCET'}, {'name': 'Regular PU', 'code': 'REG'}]


def _branch(req):
    return req.query.get('branch_id') or req.user['branch_id']


@router.get('/name-presets', authenticate)
def presets(req):
    used = {b['code'] for b in query('SELECT code FROM batches WHERE branch_id = $1', [_branch(req)])}
    return {'presets': [p for p in BATCH_PRESETS if p['code'] not in used]}


@router.get('/', authenticate)
def list_batches(req):
    # one grouped query instead of N+1 counts
    batches = query("""SELECT b.*, COALESCE(c.n, 0) AS _n FROM batches b
        LEFT JOIN (SELECT batch_id, COUNT(*) n FROM student_profiles GROUP BY batch_id) c ON c.batch_id = b.id
        WHERE b.branch_id = $1 ORDER BY b.name ASC""", [_branch(req)])
    for b in batches:
        b['studentCount'] = int(b.pop('_n'))
    return {'batches': batches}


@router.get('/:id', authenticate)
def detail(req):
    id_ = req.params['id']
    batch = query_one('SELECT * FROM batches WHERE id = $1', [id_])
    if not batch:
        raise HttpError(404, 'Batch not found.')
    students = query("""SELECT sp.id, sp.register_number, sp.name, sp.phone, sp.admission_type,
           c.name as class_name, sec.name as section_name
        FROM student_profiles sp JOIN classes c ON sp.class_id = c.id JOIN sections sec ON sp.section_id = sec.id
        WHERE sp.batch_id = $1 ORDER BY c.name ASC, sec.name ASC, sp.name ASC""", [id_])
    coverage = query("""SELECT DISTINCT sp.class_id, sp.section_id, c.name as class_name, sec.name as section_name
        FROM student_profiles sp JOIN classes c ON sp.class_id = c.id JOIN sections sec ON sp.section_id = sec.id
        WHERE sp.batch_id = $1 ORDER BY c.name ASC, sec.name ASC""", [id_])
    default_sections = query("""SELECT sec.class_id, sec.id as section_id, c.name as class_name, sec.name as section_name
        FROM sections sec JOIN classes c ON sec.class_id = c.id WHERE sec.default_batch_id = $1
        ORDER BY c.name ASC, sec.name ASC""", [id_])
    return {'batch': batch, 'students': students, 'coverage': coverage, 'defaultSections': default_sections}


@router.post('/', authenticate, require_roles('ADMIN', 'PRINCIPAL'))
def create(req):
    b = req.body
    if not b.get('name') or not b.get('code'):
        raise HttpError(400, 'name and code are required.')
    id_ = uid('batch-')
    execute('INSERT INTO batches (id, branch_id, name, code) VALUES ($1,$2,$3,$4)',
            [id_, b.get('branch_id') or req.user['branch_id'], b['name'], b['code']])
    log_audit(req, 'BATCH_CREATED', 'batches', id_, {'name': b['name'], 'code': b['code']})
    return {'success': True, 'id': id_, 'message': 'Batch created successfully.'}, 201


@router.put('/:id', authenticate, require_roles('ADMIN', 'PRINCIPAL'))
def update(req):
    id_, b = req.params['id'], req.body
    if not query_one('SELECT id FROM batches WHERE id = $1', [id_]):
        raise HttpError(404, 'Batch not found.')
    execute('UPDATE batches SET name = COALESCE($1, name), code = COALESCE($2, code) WHERE id = $3', [b.get('name'), b.get('code'), id_])
    log_audit(req, 'BATCH_UPDATED', 'batches', id_, {'name': b.get('name'), 'code': b.get('code')})
    return {'success': True, 'message': 'Batch updated successfully.'}


@router.delete('/:id', authenticate, require_roles('ADMIN', 'PRINCIPAL'))
def delete(req):
    id_ = req.params['id']
    n = int((query_one('SELECT COUNT(*) as count FROM student_profiles WHERE batch_id = $1', [id_]) or {}).get('count') or 0)
    if n > 0:
        raise HttpError(400, f'Cannot delete: {n} student(s) are still enrolled in this batch.')
    execute('DELETE FROM batches WHERE id = $1', [id_])
    log_audit(req, 'BATCH_DELETED', 'batches', id_, {})
    return {'success': True, 'message': 'Batch deleted successfully.'}
