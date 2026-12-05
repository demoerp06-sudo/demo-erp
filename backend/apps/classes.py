from core.http import Router, HttpError, uid
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit

router = Router()
CLASS_NAME_PRESETS = ['1 PUC', '2 PUC', 'Long Term']
ADMINS = ('ADMIN', 'PRINCIPAL')


def _branch(req):
    return req.query.get('branch_id') or req.user['branch_id']


def _count(sql, p):
    return int((query_one(sql, p) or {}).get('count') or 0)


@router.get('/rooms', authenticate)
def rooms(req):
    return {'rooms': query('SELECT * FROM rooms WHERE branch_id = $1 ORDER BY floor ASC, room_number ASC', [_branch(req)])}


@router.get('/name-presets', authenticate)
def presets(req):
    used = {c['name'] for c in query('SELECT name FROM classes WHERE branch_id = $1', [_branch(req)])}
    return {'presets': [n for n in CLASS_NAME_PRESETS if n not in used]}


@router.get('/', authenticate)
def list_classes(req):
    classes = query('SELECT * FROM classes WHERE branch_id = $1 ORDER BY name ASC', [_branch(req)])
    sections = query("""SELECT s.*, r.room_number, r.floor as room_floor, b.name as default_batch_name, b.code as default_batch_code,
            (SELECT COUNT(*) FROM student_profiles sp WHERE sp.section_id = s.id) AS _n
        FROM sections s LEFT JOIN rooms r ON s.room_id = r.id LEFT JOIN batches b ON s.default_batch_id = b.id
        WHERE s.class_id IN (SELECT id FROM classes WHERE branch_id = $1) ORDER BY s.name ASC""", [_branch(req)])
    counts = {r['class_id']: int(r['n']) for r in query(
        'SELECT class_id, COUNT(*) n FROM student_profiles WHERE class_id IN (SELECT id FROM classes WHERE branch_id = $1) GROUP BY class_id', [_branch(req)])}
    by_class = {}
    for s in sections:
        s['studentCount'] = int(s.pop('_n'))
        by_class.setdefault(s['class_id'], []).append(s)
    for c in classes:
        c['sections'] = by_class.get(c['id'], [])
        c['studentCount'] = counts.get(c['id'], 0)
    return {'classes': classes}


@router.post('/', authenticate, require_roles(*ADMINS))
def create(req):
    b = req.body
    if not b.get('name'):
        raise HttpError(400, 'name is required.')
    id_ = uid('cls-')
    execute('INSERT INTO classes (id, branch_id, name) VALUES ($1,$2,$3)', [id_, b.get('branch_id') or req.user['branch_id'], b['name']])
    log_audit(req, 'CLASS_CREATED', 'classes', id_, {'name': b['name']})
    return {'success': True, 'id': id_, 'message': 'Class created successfully.'}, 201


@router.put('/sections/:sectionId/room', authenticate, require_roles(*ADMINS))
def set_room(req):
    sid, room = req.params['sectionId'], req.body.get('room_id') or None
    if not query_one('SELECT id FROM sections WHERE id = $1', [sid]):
        raise HttpError(404, 'Section not found.')
    execute('UPDATE sections SET room_id = $1 WHERE id = $2', [room, sid])
    log_audit(req, 'SECTION_ROOM_ASSIGNED', 'sections', sid, {'room_id': room})
    return {'success': True, 'message': 'Classroom assigned successfully.' if room else 'Classroom unassigned.'}


@router.put('/sections/:sectionId/default-batch', authenticate, require_roles(*ADMINS))
def set_default_batch(req):
    sid, batch = req.params['sectionId'], req.body.get('batch_id') or None
    if not query_one('SELECT id FROM sections WHERE id = $1', [sid]):
        raise HttpError(404, 'Section not found.')
    execute('UPDATE sections SET default_batch_id = $1 WHERE id = $2', [batch, sid])
    log_audit(req, 'SECTION_DEFAULT_BATCH_SET', 'sections', sid, {'batch_id': batch})
    return {'success': True, 'message': 'Default batch assigned.' if batch else 'Default batch cleared.'}


@router.delete('/sections/:sectionId', authenticate, require_roles(*ADMINS))
def delete_section(req):
    sid = req.params['sectionId']
    n = _count('SELECT COUNT(*) as count FROM student_profiles WHERE section_id = $1', [sid])
    if n > 0:
        raise HttpError(400, f'Cannot delete: {n} student(s) are still enrolled in this section.')
    execute('DELETE FROM sections WHERE id = $1', [sid])
    log_audit(req, 'SECTION_DELETED', 'sections', sid, {})
    return {'success': True, 'message': 'Section deleted successfully.'}


@router.put('/:id', authenticate, require_roles(*ADMINS))
def update(req):
    id_ = req.params['id']
    if not query_one('SELECT id FROM classes WHERE id = $1', [id_]):
        raise HttpError(404, 'Class not found.')
    execute('UPDATE classes SET name = COALESCE($1, name) WHERE id = $2', [req.body.get('name'), id_])
    log_audit(req, 'CLASS_UPDATED', 'classes', id_, {'name': req.body.get('name')})
    return {'success': True, 'message': 'Class updated successfully.'}


@router.delete('/:id', authenticate, require_roles(*ADMINS))
def delete(req):
    id_ = req.params['id']
    n = _count('SELECT COUNT(*) as count FROM student_profiles WHERE class_id = $1', [id_])
    if n > 0:
        raise HttpError(400, f'Cannot delete: {n} student(s) are still enrolled in this class.')
    execute('DELETE FROM classes WHERE id = $1', [id_])
    log_audit(req, 'CLASS_DELETED', 'classes', id_, {})
    return {'success': True, 'message': 'Class deleted successfully.'}


@router.post('/:id/sections', authenticate, require_roles(*ADMINS))
def add_section(req):
    id_, b = req.params['id'], req.body
    if not b.get('name'):
        raise HttpError(400, 'name is required.')
    if not query_one('SELECT id FROM classes WHERE id = $1', [id_]):
        raise HttpError(404, 'Class not found.')
    sid = uid('sec-')
    execute('INSERT INTO sections (id, class_id, name, room_id) VALUES ($1,$2,$3,$4)', [sid, id_, b['name'], b.get('room_id') or None])
    log_audit(req, 'SECTION_CREATED', 'sections', sid, {'class_id': id_, 'name': b['name'], 'room_id': b.get('room_id') or None})
    return {'success': True, 'id': sid, 'message': 'Section added successfully.'}, 201
