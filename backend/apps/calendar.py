from core.http import Router, HttpError, uid
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit

router = Router()
MANAGER = ('ADMIN', 'PRINCIPAL', 'HOD')


@router.get('/', authenticate)
def list_events(req):
    branch_id = req.query.get('branch_id') or req.user['branch_id']
    month = req.query.get('month')
    sql, params = 'SELECT * FROM calendar_events WHERE branch_id = $1', [branch_id]
    if month:
        params.append(f'{month}%')
        sql += f' AND event_date LIKE ${len(params)}'
    sql += ' ORDER BY event_date ASC'
    return {'events': query(sql, params)}


@router.post('/', authenticate, require_roles(*MANAGER))
def create(req):
    b = req.body
    if not b.get('title') or not b.get('event_date'):
        raise HttpError(400, 'title and event_date are required.')
    id_ = uid('cal-')
    execute("""INSERT INTO calendar_events (id, branch_id, title, description, event_date, end_date, event_type, created_by)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8)""",
            [id_, b.get('branch_id') or req.user['branch_id'], b['title'], b.get('description') or None,
             b['event_date'], b.get('end_date') or None, b.get('event_type') or 'EVENT', req.user['id']])
    log_audit(req, 'CALENDAR_EVENT_CREATED', 'calendar_events', id_, {'title': b['title'], 'event_date': b['event_date']})
    return {'success': True, 'id': id_, 'message': 'Event added to the college calendar.'}, 201


@router.put('/:id', authenticate, require_roles(*MANAGER))
def update(req):
    id_, b = req.params['id'], req.body
    if not query_one('SELECT id FROM calendar_events WHERE id = $1', [id_]):
        raise HttpError(404, 'Event not found.')
    execute("""UPDATE calendar_events SET title = COALESCE($1, title), description = COALESCE($2, description),
               event_date = COALESCE($3, event_date), end_date = $4, event_type = COALESCE($5, event_type) WHERE id = $6""",
            [b.get('title'), b.get('description'), b.get('event_date'), b.get('end_date') or None, b.get('event_type'), id_])
    log_audit(req, 'CALENDAR_EVENT_UPDATED', 'calendar_events', id_, {'title': b.get('title')})
    return {'success': True, 'message': 'Event updated successfully.'}


@router.delete('/:id', authenticate, require_roles(*MANAGER))
def delete(req):
    id_ = req.params['id']
    execute('DELETE FROM calendar_events WHERE id = $1', [id_])
    log_audit(req, 'CALENDAR_EVENT_DELETED', 'calendar_events', id_, {})
    return {'success': True, 'message': 'Event removed from the college calendar.'}
